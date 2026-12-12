"""Run one stack in a fresh mocked Pulumi runtime; never contacts GCP."""
import json
import sys

import pulumi
from pulumi.runtime import Mocks

from foundation import build
from settings import Settings


class Cloud(Mocks):
    def __init__(self):
        self.resources = []
        self.calls = []

    def new_resource(self, args):
        state = dict(args.inputs)
        state.setdefault("name", args.name)
        if args.typ == "gcp:serviceaccount/account:Account":
            state["email"] = f"{state['accountId']}@{state['project']}.iam.gserviceaccount.com"
        self.resources.append({"type": args.typ, "name": args.name, "inputs": state})
        return [f"{args.name}-id", state]

    def call(self, args):
        self.calls.append({"token": args.token, "args": args.args})
        return {**args.args, "name": args.args.get("name", args.args.get("repositoryId", "resource"))}


cloud = Cloud()
pulumi.runtime.set_mocks(cloud, project="atlas-infrastructure", stack="test", preview=True)
settings = Settings(project="test-project", mode=sys.argv[1], bucket_name="existing-artifacts",
                    authorized_cidrs=("203.0.113.10/32",))


@pulumi.runtime.test
def run():
    result = build(settings)

    def verify(outputs):
        print(json.dumps({"outputs": outputs, "resources": cloud.resources, "calls": cloud.calls}))

    return pulumi.Output.all(**result).apply(verify)


run()
