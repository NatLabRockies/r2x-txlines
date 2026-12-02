import pandas as pd

from transmissionlines.user_api import build

catalog = build.open_catalog()
choices = [choice for choice in catalog.conductors(family="ACCC")
           if choice["codeword"] == "IRVING"]
print(catalog.format_choices(choices))
# conductor = build.conductor(catalog, record_id="ACCC:609.5:irving:uls")
# assert conductor.equipment.weight_lb_kft is not None
# assert conductor.equipment.rated_strength_lb is not None
# assert conductor.equipment.total_area_in2 is not None

choices = catalog.conductors()
choices_df = pd.DataFrame(choices)

choices = [choice for choice in catalog.conductors(family="ACCC")]
choices = pd.DataFrame(catalog.conductors(family="ACCC"))
choices.to_csv("choices_accc.csv", index=False)
# print(choices_df.to_string(index=False))

# families = sorted({choice["family"] for choice in catalog.conductors()})

# print("Unique family conductors:")
# print(families)

# if choices:
#     record = catalog.select("conductors", record_id=choices[0]["record_id"])
#     properties = record.model_dump(exclude_none=True)

#     units = {
#         "_inch": "in",
#         "_in": "in",
#         "_in2": "in²",
#         "_ft": "ft",
#         "_kcmil": "kcmil",
#         "_lb_kft": "lb/kft",
#         "_lb": "lb",
#         "_mohm_kft": "MΩ/kft",
#         "_ohm_kft": "Ω/kft",
#         "_a": "A",
#         "_c": "°C",
#     }

    # width = max(len("Property"), *(len(name) for name in properties))
    # print(f'{"Property":<{width}}  {"Value":<20}  Unit')

    # for name, value in properties.items():
    #     unit = next((unit for suffix, unit in units.items() if name.endswith(suffix)), "-")
    #     print(f"{name:<{width}}  {str(value):<20}  {unit}")