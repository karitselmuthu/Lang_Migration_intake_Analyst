"""Generate a secret-free Langflow 1.14.1 export from installed node templates."""

from copy import deepcopy
import importlib.resources
import json
from pathlib import Path

from lfx.custom.custom_component.component import Component
from lfx.custom.utils import build_custom_component_template


HERE = Path(__file__).resolve().parent
SOURCE = HERE / "review_component.py"
OUTPUT = HERE / "migration-intake-review.json"


def edge(source: dict, output_name: str, target: dict, input_name: str) -> dict:
    source_id, target_id = source["id"], target["id"]
    source_type = source["data"]["type"]
    source_handle = {"dataType": source_type, "id": source_id, "name": output_name,
                     "output_types": ["Message"]}
    target_handle = {"fieldName": input_name, "id": target_id,
                     "inputTypes": ["Message"], "type": "str"}
    encoded_source = json.dumps(source_handle, ensure_ascii=False).replace('"', "œ")
    encoded_target = json.dumps(target_handle, ensure_ascii=False).replace('"', "œ")
    return {"animated": False, "className": "",
            "data": {"sourceHandle": source_handle, "targetHandle": target_handle},
            "id": f"reactflow__edge-{source_id}{encoded_source}-{target_id}{encoded_target}",
            "selected": False, "source": source_id, "sourceHandle": encoded_source,
            "target": target_id, "targetHandle": encoded_target}


def build() -> dict:
    template_path = importlib.resources.files("langflow").joinpath(
        "initial_setup/starter_projects/Basic Prompting.json")
    starter = json.loads(template_path.read_text(encoding="utf-8"))
    incoming = {node["data"].get("type"): node for node in starter["data"]["nodes"]
                if node["data"].get("type") in ("ChatInput", "ChatOutput")}
    chat_input, chat_output = deepcopy(incoming["ChatInput"]), deepcopy(incoming["ChatOutput"])
    chat_input["position"] = {"x": 0, "y": 0}
    chat_output["position"] = {"x": 900, "y": 0}
    chat_input["data"]["node"]["template"]["input_value"]["value"] = (
        '{"action":"start","document":"Invoice API. Linux containers are already deployed. '
        'No host OS access is required."}')
    built, _ = build_custom_component_template(
        Component(_code=SOURCE.read_text(encoding="utf-8")), class_name="IntakeReviewComponent")
    custom_id = "IntakeReview-a84bf"
    custom = {"id": custom_id, "type": "genericNode", "position": {"x": 450, "y": 0},
              "data": {"id": custom_id, "type": "IntakeReview", "display_name": built["display_name"],
                       "description": built["description"], "node": built,
                       "selected_output": "result"}}
    return {"id": "2c991413-a438-4c8c-8069-13182a99125e",
            "name": "Migration Intake Review", "description": "Local architect review via authenticated intake API",
            "last_tested_version": "1.14.1", "tags": ["migration", "review"],
            "is_component": False, "locked": False, "endpoint_name": "migration-intake-review",
            "data": {"nodes": [chat_input, custom, chat_output],
                     "edges": [edge(chat_input, "message", custom, "command"),
                               edge(custom, "result", chat_output, "input_value")],
                     "viewport": {"x": 0, "y": 0, "zoom": 1}}}


if __name__ == "__main__":
    OUTPUT.write_text(json.dumps(build(), indent=2, ensure_ascii=False) + "\n", encoding="utf-8")
    print(OUTPUT)
