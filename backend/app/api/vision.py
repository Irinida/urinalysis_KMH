"""REST API router for Computer Vision, IQA, and Ten-Pad Detection (/api/vision)."""

from fastapi import APIRouter, Depends
from fastapi.responses import FileResponse
from sqlalchemy.orm import Session

from app.database.connection import get_db
from app.schemas.vision import VisionAnalysisResponse
from app.services import vision_service

router = APIRouter(prefix="/vision", tags=["Computer Vision & Pad Detection"])


@router.post(
    "/analyze/{image_id}",
    response_model=VisionAnalysisResponse,
    summary="Run OpenCV preprocessing, quality assessment, and YOLOv8 ten-pad detection",
)
def analyze_image(
    image_id: str,
    db: Session = Depends(get_db),
) -> VisionAnalysisResponse:
    return vision_service.run_vision_analysis(db, image_id)


@router.get(
    "/results/{image_id}",
    response_model=VisionAnalysisResponse,
    summary="Retrieve stored vision analysis and pad detection results for an image",
)
def get_results(image_id: str) -> VisionAnalysisResponse:
    return vision_service.get_vision_results(image_id)


@router.get(
    "/artifacts/{image_id}/{artifact_path:path}",
    summary="Serve generated annotated strip image or cropped pad PNG artifact",
)
def get_artifact(image_id: str, artifact_path: str) -> FileResponse:
    file_path, mime_type = vision_service.resolve_vision_artifact_path(image_id, artifact_path)
    return FileResponse(
        path=file_path,
        media_type=mime_type,
        filename=file_path.name,
        content_disposition_type="inline",
        headers={"X-Content-Type-Options": "nosniff"},
    )
