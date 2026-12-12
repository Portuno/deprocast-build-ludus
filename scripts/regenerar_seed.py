"""Regenera ludus/seed.py a partir de tenants/galturn.example.json."""
import json
import pprint
from pathlib import Path

root = Path(__file__).resolve().parent.parent
data = json.loads((root / "tenants/galturn.example.json").read_text())
(root / "ludus/seed.py").write_text(
    '"""Copia de tenants/galturn.example.json, por si la carpeta tenants/ no viaja con el despliegue.\n\n'
    'Si cambias la ficha, regenera este archivo con: python scripts/regenerar_seed.py\n"""\n\n'
    "GALTURN = " + pprint.pformat(data, width=110, sort_dicts=False) + "\n"
)
