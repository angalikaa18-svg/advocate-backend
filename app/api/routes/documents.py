import uuid
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from sqlalchemy import false, or_, select
from sqlalchemy.orm import Session, joinedload

from app.api.deps import require
from app.api.pagination import PageParams, paginate
from app.core.config import settings
from app.db.session import get_db
from app.models import Case, Client, Document, User
from app.schemas.common import Page
from app.schemas.modules import DocumentOut
from app.services import case_service as svc

router = APIRouter(prefix="/documents", tags=["Documents"])
ALLOWED = {".pdf", ".doc", ".docx", ".xls", ".xlsx", ".jpg", ".jpeg", ".png", ".txt", ".csv"}
DOC_TYPES = {"Petition", "Affidavit", "Order", "Vakalatnama", "Annexure", "Correspondence", "ID proof", "Other"}
INLINE_TYPES = {".pdf", ".jpg", ".jpeg", ".png"}
EXT_CONTENT_TYPES = {
    ".pdf": "application/pdf",
    ".doc": "application/msword",
    ".docx": "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
    ".xls": "application/vnd.ms-excel",
    ".xlsx": "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
    ".jpg": "image/jpeg",
    ".jpeg": "image/jpeg",
    ".png": "image/png",
    ".txt": "text/plain; charset=utf-8",
    ".csv": "text/csv; charset=utf-8",
}


def upload_dir() -> Path:
    path = Path(settings.UPLOAD_DIR).resolve()
    path.mkdir(parents=True, exist_ok=True)
    return path


def get_or_404(db: Session, doc_id: int, user: User | None = None) -> Document:
    d = db.get(Document, doc_id)
    if not d:
        raise HTTPException(404, "Document not found")
    if user and user.role == "Client":
        owns_client = user.client_id is not None and d.client_id == user.client_id
        owns_case = user.client_id is not None and d.case_obj is not None and d.case_obj.client_id == user.client_id
        if not (owns_client or owns_case):
            raise HTTPException(404, "Document not found")
    return d


@router.get("", response_model=Page[DocumentOut])
def list_documents(q: str = "", case_id: int | None = None, client_id: int | None = None, params: PageParams = Depends(),
                   db: Session = Depends(get_db), user: User = Depends(require("documents.read"))):
    stmt = select(Document).options(joinedload(Document.case_obj), joinedload(Document.client_obj), joinedload(Document.uploader)).order_by(Document.id.desc())
    if user.role == "Client":
        if case_id is not None:
            case = db.get(Case, case_id)
            if not case or not user.client_id or case.client_id != user.client_id:
                raise HTTPException(404, "Case not found")
        if client_id is not None and (not user.client_id or client_id != user.client_id):
            raise HTTPException(404, "Client not found")
        if not user.client_id:
            stmt = stmt.where(false())
        else:
            stmt = stmt.where(or_(Document.client_id == user.client_id, Document.case_obj.has(Case.client_id == user.client_id)))
    if q.strip():
        stmt = stmt.where(or_(Document.filename.ilike(f"%{q.strip()}%"), Document.doc_type.ilike(f"%{q.strip()}%")))
    if case_id:
        stmt = stmt.where(Document.case_id == case_id)
    if client_id:
        stmt = stmt.where(Document.client_id == client_id)
    return paginate(db, stmt, params)


@router.post("", response_model=DocumentOut, status_code=201)
async def upload_document(file: UploadFile = File(...), case_id: int | None = Form(None), client_id: int | None = Form(None),
                          doc_type: str = Form("Other"), db: Session = Depends(get_db), user=Depends(require("documents.write"))):
    if not case_id and not client_id:
        raise HTTPException(422, "Link the document to a case or a client")
    if case_id and not db.get(Case, case_id):
        raise HTTPException(422, "Selected case does not exist")
    if client_id and not db.get(Client, client_id):
        raise HTTPException(422, "Selected client does not exist")
    if doc_type not in DOC_TYPES:
        doc_type = "Other"
    original = Path(file.filename or "file").name[:200]
    ext = Path(original).suffix.lower()
    if ext not in ALLOWED:
        raise HTTPException(415, f"File type {ext or '(none)'} is not allowed. Allowed: {', '.join(sorted(ALLOWED))}")
    stored = f"{uuid.uuid4().hex}{ext}"
    dest = upload_dir() / stored
    limit, size = settings.MAX_UPLOAD_MB * 1024 * 1024, 0
    with open(dest, "wb") as out:
        while chunk := await file.read(1024 * 1024):
            size += len(chunk)
            if size > limit:
                out.close(); dest.unlink(missing_ok=True)
                raise HTTPException(413, f"File is larger than {settings.MAX_UPLOAD_MB} MB")
            out.write(chunk)
    if size == 0:
        dest.unlink(missing_ok=True)
        raise HTTPException(422, "The uploaded file is empty")
    doc = Document(case_id=case_id, client_id=client_id, uploaded_by_id=user.id, doc_type=doc_type, filename=original,
                   stored_name=stored, content_type=EXT_CONTENT_TYPES.get(ext, "application/octet-stream"), size=size)
    db.add(doc); db.flush()
    if case_id:
        svc.log_event(db, case_id, user, "Document added", f"{doc_type}: {original}")
    db.commit(); db.refresh(doc)
    return doc


@router.get("/{doc_id}/download")
def download_document(doc_id: int, inline: bool = False, db: Session = Depends(get_db), user: User = Depends(require("documents.read"))):
    doc = get_or_404(db, doc_id, user)
    path = (upload_dir() / doc.stored_name).resolve()
    if upload_dir() not in path.parents or not path.is_file():
        raise HTTPException(404, "File is missing from storage")
    ext = Path(doc.filename).suffix.lower()
    can_inline = inline and ext in INLINE_TYPES
    media_type = EXT_CONTENT_TYPES.get(ext, "application/octet-stream")
    return FileResponse(
        path,
        media_type=media_type,
        filename=doc.filename,
        content_disposition_type="inline" if can_inline else "attachment",
        headers={"X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox"},
    )


@router.delete("/{doc_id}", status_code=204)
def delete_document(doc_id: int, db: Session = Depends(get_db), user=Depends(require("documents.delete"))):
    doc = get_or_404(db, doc_id)
    (upload_dir() / doc.stored_name).unlink(missing_ok=True)
    if doc.case_id:
        svc.log_event(db, doc.case_id, user, "Document removed", doc.filename)
    db.delete(doc); db.commit()
