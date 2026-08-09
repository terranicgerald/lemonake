@app.delete("/api/documents/{doc_id}")
def delete_document(doc_id: int, current_user=Depends(get_current_user)):
    doc = db.query(Document).filter(Document.id == doc_id).first()
    if doc.owner_id != current_user.id:
        raise HTTPException(status_code=403, detail="Not yours")
    db.delete(doc)
    db.commit()
    return {"deleted": doc_id}
