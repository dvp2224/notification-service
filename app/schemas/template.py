from pydantic import BaseModel


class TemplateOut(BaseModel):
    name: str
    channel: str | None
    subject_template: str | None
    body_template: str

    model_config = {"from_attributes": True}
