"""Descarga de reportes como Excel: la pantalla manda lo que muestra y aquí se le da formato."""
import re
from typing import Any, Dict, List, Optional

from fastapi import APIRouter, Depends, Response
from pydantic import BaseModel, Field

from app.core.deps import get_current_user
from app.modules.identity.models import User
from app.shared.excel import libro_excel

router = APIRouter(prefix="/exportar", tags=["Exportar"])


class Bloque(BaseModel):
    titulo: Optional[str] = Field(default=None, max_length=200)
    encabezado: List[str] = Field(default_factory=list, max_length=40)
    formatos: List[Optional[str]] = Field(default_factory=list, max_length=40)
    filas: List[List[Any]] = Field(default_factory=list, max_length=50000)
    negrita_primera: bool = False


class ExcelIn(BaseModel):
    archivo: str = Field(min_length=1, max_length=120)
    hoja: str = Field(default="Reporte", max_length=31)
    bloques: List[Bloque] = Field(min_length=1, max_length=20)


@router.post("/excel")
def excel(datos: ExcelIn, _: User = Depends(get_current_user)):
    nombre = re.sub(r"[^A-Za-z0-9._-]+", "-", datos.archivo).replace("..", "").strip("-.") or "reporte"
    if not nombre.lower().endswith(".xlsx"):
        nombre += ".xlsx"
    bloques: List[Dict[str, Any]] = [b.model_dump() for b in datos.bloques]
    return Response(
        content=libro_excel(datos.hoja, bloques),
        media_type="application/vnd.openxmlformats-officedocument.spreadsheetml.sheet",
        headers={"Content-Disposition": f'attachment; filename="{nombre}"'},
    )
