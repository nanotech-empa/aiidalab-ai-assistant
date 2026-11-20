"""Application-owned tools, with schema validation and explicit action review."""

import json
import uuid
from dataclasses import dataclass

from jsonschema import ValidationError, validate


def object_schema(properties=None, required=()):
    return {
        "type": "object",
        "properties": properties or {},
        "required": list(required),
        "additionalProperties": False,
    }


@dataclass
class Tool:
    name: str
    description: str
    schema: dict
    handler: object
    action: bool = False
    describe: object = None


class ToolRegistry:
    def __init__(self, audit=None):
        self.tools = {}
        self.pending = {}
        self.audit = audit or (lambda *args: None)

    def add(self, name, description, schema, handler, action=False, describe=None):
        if name in self.tools:
            raise ValueError(f"Duplicate tool: {name}")
        self.tools[name] = Tool(name, description, schema, handler, action, describe)

    def definitions(self):
        return [
            {"name": t.name, "description": t.description, "parameters": t.schema}
            for t in self.tools.values()
        ]

    def call(self, name, arguments, *, approved=False, action_id=None):
        try:
            tool = self.tools[name]
            validate(arguments, tool.schema)
            if tool.action and not approved:
                details = tool.describe(**arguments) if tool.describe else None
                token = str(uuid.uuid4())
                self.pending[token] = (name, json.loads(json.dumps(arguments)))
                result = {
                    "status": "awaiting_confirmation",
                    "action_id": token,
                    "tool": name,
                    "arguments": arguments,
                    "message": (
                        "The action is shown in the chat for execution. It has not run."
                    ),
                }
                if details is not None:
                    result["review"] = details
            else:
                result = tool.handler(**arguments)
            json.dumps(result)  # No ORM objects may cross this boundary.
        except ValidationError as exc:
            field = ".".join(str(part) for part in exc.absolute_path) or "arguments"
            result = {
                "error": f"{name}: {field}: {exc.message}",
                "error_type": "ValidationError",
            }
        except Exception as exc:
            result = {"error": str(exc), "error_type": type(exc).__name__}
        evidence = result
        if action_id:
            evidence = {"confirmed_action_id": action_id, "result": result}
        self.audit(name, arguments, evidence)
        return result

    def approve(self, token):
        # Consume before execution: repeated clicks cannot run an action twice.
        name, args = self.pending.pop(token)
        return self.call(name, args, approved=True, action_id=token)
