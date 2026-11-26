"""Flow Drafting: ATLAS turns a description of a user journey and the service's API document into a UserFlow.

The user reviews and edits the draft in the step-by-step form before anything runs. Input values never reach the
model: the request carries input names only, and the coordinator blanks any value in `current_flow`. A repair
request adds the flow that was tried and how its first failing step failed (the masked sample from the trial run).
"""

from enum import Enum

from pydantic import Field, model_validator

from .campaign import FLOW_VARIABLE, UserFlow, _Model

MAX_API_DOCUMENT_CHARS = 2_000_000  # an uploaded document; the agent sends a compact form of it to the model
MAX_DESCRIPTION_CHARS = 4000


class FlowInputName(_Model):
    """An input the user has defined: its name and whether it is secret, never its value."""
    name: str = Field(pattern=FLOW_VARIABLE)
    secret: bool = False


class FlowFailure(_Model):
    """How a trial run's first failing step failed (from the flow result: reason and masked sample)."""
    step_index: int = Field(ge=0, le=9)
    reason: str = Field(min_length=1, max_length=300)
    sample: str | None = Field(default=None, max_length=500)


class FlowDraftRequest(_Model):
    request_id: str = Field(min_length=1, max_length=100)
    description: str = Field(min_length=1, max_length=MAX_DESCRIPTION_CHARS)
    api_document: str = Field(min_length=1, max_length=MAX_API_DOCUMENT_CHARS)
    api_document_name: str | None = Field(default=None, max_length=200)
    inputs: list[FlowInputName] = Field(default_factory=list, max_length=20)
    current_flow: UserFlow | None = None  # repair: the flow that was tried, with input values blank
    failure: FlowFailure | None = None

    @model_validator(mode="after")
    def _repair(self):
        if self.failure is not None:
            if self.current_flow is None:
                raise ValueError("a failure needs the current_flow it happened in")
            if self.failure.step_index >= len(self.current_flow.steps):
                raise ValueError("failure.step_index is not a step of current_flow")
        if self.current_flow is not None and any(i.value for i in self.current_flow.inputs):
            raise ValueError("current_flow input values must be blank: values never reach the model")
        return self


class FlowDraftStatus(str, Enum):
    DRAFTED = "DRAFTED"
    FAILED = "FAILED"  # the model could not produce a valid flow; `reason` says why


class FlowDraftResult(_Model):
    status: FlowDraftStatus
    flow: UserFlow | None = None  # input values are blank: the user fills them in
    added_inputs: list[str] = Field(default_factory=list)  # inputs the draft needs that the user had not defined
    step_notes: list[str] = Field(default_factory=list)  # one per step: which API operation it uses, what it assumes
    notes: list[str] = Field(default_factory=list)  # assumptions and anything the user should check
    reason: str | None = None

    @model_validator(mode="after")
    def _shape(self):
        if self.status == FlowDraftStatus.DRAFTED and self.flow is None:
            raise ValueError("a DRAFTED result needs a flow")
        if self.status == FlowDraftStatus.FAILED and not self.reason:
            raise ValueError("a FAILED result needs a reason")
        return self
