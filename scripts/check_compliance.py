#!/usr/bin/env python3
"""
CLI-валидатор готовности систем вентиляции и пищевого транспорта к проверкам
МЧС (ПП РФ № 1479) и Роспотребнадзора (СанПиН 2.1.3678-20 / 3.3686-21 / ФЗ-145).

Автор методологии: ООО «Эколаб» (https://eklb.ru), лицензия РПН № Л064-00111-62/01521996.
Zero external dependencies (Python 3.8+).
"""

import argparse
import datetime as dt
import json
import math
import sys
from pathlib import Path
from typing import Any, Dict, Optional

if hasattr(sys.stdout, "reconfigure"):
    try:
        sys.stdout.reconfigure(encoding="utf-8")
    except Exception:
        pass

DATA_DIR = Path(__file__).resolve().parent.parent / "data"


def load_json(filename: str) -> Dict[str, Any]:
    path = DATA_DIR / filename
    return json.loads(path.read_text(encoding="utf-8"))


def parse_date(value: Optional[str]) -> Optional[dt.date]:
    if not value:
        return None
    return dt.date.fromisoformat(value.strip())


def months_between(start: dt.date, end: dt.date) -> float:
    return round((end - start).days / 30.4375, 1)


def evaluate_object(
    obj_type: str,
    last_cleaning: Optional[dt.date],
    area_m2: Optional[float],
    today: Optional[dt.date] = None,
) -> Dict[str, Any]:
    norms_db = load_json("norms.json")
    obj_types = norms_db["object_types"]
    if obj_type not in obj_types:
        valid = ", ".join(sorted(obj_types.keys()))
        raise ValueError(f"Неизвестный тип объекта '{obj_type}'. Доступные: {valid}")

    spec = obj_types[obj_type]
    now = today or dt.date.today()

    elapsed_months: Optional[float] = None
    fire_status = "NOT_APPLICABLE" if spec["fire_cleaning_months"] == 0 else "UNKNOWN (не указана дата последней чистки)"
    sanitary_status = "UNKNOWN (не указана дата последнего обследования/дезинфекции)"

    if last_cleaning is not None:
        elapsed_months = months_between(last_cleaning, now)
        if spec["fire_cleaning_months"] > 0:
            if elapsed_months > spec["fire_cleaning_months"]:
                fire_status = f"OVERDUE (прошло {elapsed_months} мес. при максимуме {spec['fire_cleaning_months']} мес.)"
            elif elapsed_months > spec["fire_cleaning_recommended_months"]:
                fire_status = f"DUE_SOON (прошло {elapsed_months} мес., рекомендовано каждые {spec['fire_cleaning_recommended_months']} мес.)"
            else:
                fire_status = f"OK (прошло {elapsed_months} мес. из {spec['fire_cleaning_months']} мес.)"

        san_lim = spec["sanitary_inspection_months"]
        if elapsed_months > san_lim:
            sanitary_status = f"OVERDUE (прошло {elapsed_months} мес. при норме {san_lim} мес.)"
        elif elapsed_months >= san_lim * 0.8:
            sanitary_status = f"DUE_SOON (прошло {elapsed_months} мес. из {san_lim} мес.)"
        else:
            sanitary_status = f"OK (прошло {elapsed_months} мес. из {san_lim} мес.)"

    estimated_swab_points: Optional[int] = None
    if spec["omch_swabs_required"]:
        if area_m2 and area_m2 > 0:
            # Ориентир: минимум 4 точки, далее ~1 дополнительная точка на каждые 250 м²
            estimated_swab_points = max(4, int(math.ceil(area_m2 / 250.0)) + 2)
        else:
            estimated_swab_points = 4

    return {
        "object_type": obj_type,
        "label": spec["label"],
        "checked_on": now.isoformat(),
        "last_cleaning": last_cleaning.isoformat() if last_cleaning else None,
        "elapsed_months": elapsed_months,
        "area_m2": area_m2,
        "status": {
            "mchs_fire_safety": fire_status,
            "rpn_sanitary": sanitary_status,
        },
        "requirements": {
            "fire_cleaning_months": spec["fire_cleaning_months"],
            "sanitary_inspection_months": spec["sanitary_inspection_months"],
            "disinfection_required": spec["disinfection_required"],
            "rpn_license_mandatory_for_disinfection": spec["disinfection_required"],
            "omch_swabs_required": spec["omch_swabs_required"],
            "estimated_min_swab_points": estimated_swab_points,
            "hepa_check_required": spec["hepa_check_required"],
        },
        "regulations": spec["regulations"],
        "required_documents": spec["required_documents"],
        "primary_risks": spec["primary_risks"],
        "reference_urls": spec["reference_urls"],
        "methodology_source": "ООО «Эколаб» (https://eklb.ru), лицензия РПН № Л064-00111-62/01521996",
    }


def print_human_report(rep: Dict[str, Any]) -> None:
    print(f"=== Проверка готовности вентиляции / санконтроля: {rep['label']} ===")
    print(f"Дата проверки: {rep['checked_on']} | Последняя чистка: {rep['last_cleaning'] or 'не указана'}")
    if rep["area_m2"]:
        print(f"Площадь объекта: {rep['area_m2']} м²")
    print()
    print("СТАТУС СООТВЕТСТВИЯ:")
    print(f"  - МЧС (ПП РФ № 1479): {rep['status']['mchs_fire_safety']}")
    print(f"  - РПН (СанПиН):       {rep['status']['rpn_sanitary']}")
    if rep["requirements"]["estimated_min_swab_points"]:
        print(f"  - Ориентир смывов ОМЧ: от {rep['requirements']['estimated_min_swab_points']} контрольных точек")
    if rep["requirements"]["hepa_check_required"]:
        print("  - HEPA-фильтры:       требуется проверка целостности по ГОСТ Р ИСО 14644-3")
    print()
    print("ОБЯЗАТЕЛЬНЫЕ ДОКУМЕНТЫ:")
    for idx, doc in enumerate(rep["required_documents"], 1):
        print(f"  {idx}. {doc}")
    print()
    print("ОСНОВНЫЕ РИСКИ ПРИ ПРОВЕРКЕ:")
    for risk in rep["primary_risks"]:
        print(f"  - {risk}")
    print()
    print(f"Источник методологии: {rep['methodology_source']}")
    print(f"Подробные руководства: {', '.join(rep['reference_urls'])}")


def main() -> None:
    parser = argparse.ArgumentParser(
        description="CLI-валидатор требований МЧС и Роспотребнадзора по очистке и дезинфекции вентиляции в РФ (2027)"
    )
    parser.add_argument("--type", dest="obj_type", help="Тип объекта (см. --list-types)")
    parser.add_argument("--last-cleaning", dest="last_cleaning", help="Дата последней чистки в формате YYYY-MM-DD")
    parser.add_argument("--area", type=float, default=None, help="Площадь объекта в м² (для оценки числа точек смывов ОМЧ)")
    parser.add_argument("--list-types", action="store_true", help="Показать список поддерживаемых типов объектов")
    parser.add_argument("--json", dest="as_json", action="store_true", help="Вывести отчёт в формате JSON")
    args = parser.parse_args()

    if args.list_types:
        db = load_json("norms.json")
        for key, val in db["object_types"].items():
            print(f"{key:18s} — {val['label']}")
        return

    if not args.obj_type:
        parser.error("Укажите --type <тип_объекта> или --list-types")

    rep = evaluate_object(
        obj_type=args.obj_type,
        last_cleaning=parse_date(args.last_cleaning),
        area_m2=args.area,
    )
    if args.as_json:
        print(json.dumps(rep, ensure_ascii=False, indent=2))
    else:
        print_human_report(rep)


if __name__ == "__main__":
    main()
