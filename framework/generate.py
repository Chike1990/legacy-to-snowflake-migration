"""
Render transform SQL from the YAML mappings, using Jinja2 templates.
The generated SQL is committed to the repo (generated/) so a reviewer can
read exactly what runs without executing anything.

Run: python framework/generate.py
"""
from pathlib import Path

import yaml
from jinja2 import Environment, FileSystemLoader

ROOT = Path(__file__).resolve().parent.parent
MAPPINGS_DIR = ROOT / "mappings"
TEMPLATES_DIR = ROOT / "templates"
GENERATED_DIR = ROOT / "generated"

TABLES = ["clients", "cases", "payments"]


def main() -> None:
    env = Environment(loader=FileSystemLoader(str(TEMPLATES_DIR)), trim_blocks=True, lstrip_blocks=True)
    GENERATED_DIR.mkdir(exist_ok=True)

    for table in TABLES:
        mapping = yaml.safe_load((MAPPINGS_DIR / f"{table}.yaml").read_text())
        template = env.get_template(f"{table}_transform.sql.j2")
        rendered = template.render(**mapping)
        out_path = GENERATED_DIR / f"{table}_transform.sql"
        out_path.write_text(rendered)
        print(f"Generated {out_path} from mappings/{table}.yaml")


if __name__ == "__main__":
    main()
