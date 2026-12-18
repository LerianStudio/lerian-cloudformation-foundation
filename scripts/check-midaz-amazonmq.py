#!/usr/bin/env python3
"""Behavioural checks for the optional Amazon MQ broker in the Midaz template.

products/midaz/infrastructure.yaml takes EnableAmazonMQ ("true" by default, or
"false"). With "false" the AmazonMQStack resource and its three outputs
(AmazonMQEndpoint, AmazonMQKMSKeyArn, AmazonMQSecretArn) must disappear, the
admin username may be omitted or empty, and nothing else may change; with the
default the stack must be exactly what it was before the parameter existed. A
Rules entry requires a non-empty AmazonMQAdminUsername while the broker is on.

This script does not read an implementation to decide that. It renders the
template the way CloudFormation would decide it, for a matrix of supplied
parameters, and compares the outcome with what the change promises: which
requests are refused, which resources and outputs survive, and that no output
points at a resource its Conditions removed.

What it cannot prove: it emulates parameter validation (AllowedValues,
AllowedPattern, MinLength, MaxLength), Rules and Conditions locally and never
calls AWS. It does not prove AWS-side validation, what a change set shows, or
what an update of an existing stack deletes or replaces, and it knows only the
intrinsics this template uses (any other one inside a Condition or Rule stops it
with an error instead of a guess).

Run: python3 scripts/check-midaz-amazonmq.py
"""

import json
import pathlib
import re
import sys

import yaml

TEMPLATE = pathlib.Path(__file__).resolve().parent.parent / "products/midaz/infrastructure.yaml"
SUB_PLACEHOLDER = re.compile(r"\$\{([^}]*)\}")
MQ_OUTPUTS = {"AmazonMQEndpoint", "AmazonMQKMSKeyArn", "AmazonMQSecretArn"}
MSK_OUTPUTS = {"MSKBootstrapBrokersSaslScram", "MSKScramSecretArn"}


class CFNLoader(yaml.SafeLoader):
    """Keeps intrinsics as {tag: value} instead of discarding them."""


def _intrinsic(loader, suffix, node):
    if isinstance(node, yaml.ScalarNode):
        return {suffix: loader.construct_scalar(node)}
    if isinstance(node, yaml.SequenceNode):
        return {suffix: loader.construct_sequence(node, deep=True)}
    return {suffix: loader.construct_mapping(node, deep=True)}


CFNLoader.add_multi_constructor("!", _intrinsic)


def norm(node):
    """Long-form keys read like short-form tags: Fn::ImportValue == !ImportValue."""
    if isinstance(node, dict):
        return {(k[4:] if k.startswith("Fn::") else k): norm(v) for k, v in node.items()}
    if isinstance(node, list):
        return [norm(item) for item in node]
    return node


def load_template():
    return norm(yaml.load(TEMPLATE.read_text(), Loader=CFNLoader))


class Rejected(Exception):
    """CloudFormation would refuse the request before provisioning."""


def scalar(value, params):
    if isinstance(value, dict) and set(value) == {"Ref"}:
        return str(params[value["Ref"]])
    if isinstance(value, (str, int, float, bool)):
        return str(value)
    raise TypeError(f"unsupported value in a condition: {value!r}")


def truth(expr, params, conds):
    if not isinstance(expr, dict) or len(expr) != 1:
        raise TypeError(f"unsupported condition expression: {expr!r}")
    ((op, arg),) = expr.items()
    if op == "Equals":
        left, right = (scalar(item, params) for item in arg)
        return left == right
    if op == "Not":
        return not truth(arg[0], params, conds)
    if op == "And":
        return all(truth(item, params, conds) for item in arg)
    if op == "Or":
        return any(truth(item, params, conds) for item in arg)
    if op == "Condition":
        return truth(conds[arg], params, conds)
    raise TypeError(f"unsupported intrinsic in a condition or rule: {op}")


def resolve_parameters(supplied, declared):
    unknown = set(supplied) - set(declared)
    if unknown:
        raise Rejected(f"parameters not in the template: {sorted(unknown)}")
    values = {}
    for name, spec in declared.items():
        if name in supplied:
            value = supplied[name]
        elif "Default" in spec:
            value = spec["Default"]
        else:
            raise Rejected(f"parameter {name} has no value and no Default")
        if spec.get("Type") == "String":
            if "AllowedValues" in spec and value not in spec["AllowedValues"]:
                raise Rejected(f"parameter {name}: {value!r} is not an allowed value")
            if "AllowedPattern" in spec and not re.fullmatch(spec["AllowedPattern"], value):
                raise Rejected(f"parameter {name}: {value!r} does not match AllowedPattern")
            if len(value) < int(spec.get("MinLength", 0)):
                raise Rejected(f"parameter {name}: shorter than MinLength")
            if len(value) > int(spec.get("MaxLength", len(value))):
                raise Rejected(f"parameter {name}: longer than MaxLength")
        values[name] = value
    return values


def render(supplied, doc=None):
    """(resources, outputs) CloudFormation would keep for these parameters."""
    doc = norm(doc if doc is not None else load_template())
    values = resolve_parameters(supplied, doc.get("Parameters", {}))
    conds = doc.get("Conditions", {})
    for rule_name, rule in doc.get("Rules", {}).items():
        if "RuleCondition" in rule and not truth(rule["RuleCondition"], values, conds):
            continue
        for assertion in rule["Assertions"]:
            if not truth(assertion["Assert"], values, conds):
                raise Rejected(f"rule {rule_name}: {assertion.get('AssertDescription', 'assertion failed')}")

    def kept(body):
        return "Condition" not in body or truth({"Condition": body["Condition"]}, values, conds)

    declared = doc.get("Resources", {})
    resources = {name: body for name, body in declared.items() if kept(body)}
    outputs = {name: body for name, body in doc.get("Outputs", {}).items() if kept(body)}

    def link(name, owner):
        if name in values or name.startswith("AWS::") or name in resources:
            return
        if name in declared:
            raise Rejected(f"unresolved dependency: {owner} points at {name}, which its Condition removed")
        raise KeyError(f"{owner} names {name}, which is no parameter, resource or pseudo parameter")

    def walk(node, owner):
        if isinstance(node, list):
            for item in node:
                walk(item, owner)
        elif isinstance(node, dict):
            if len(node) == 1:
                ((op, arg),) = node.items()
                if op == "Ref":
                    return link(arg, owner)
                if op == "GetAtt":
                    return link((arg if isinstance(arg, str) else arg[0]).split(".")[0], owner)
                if op == "Sub":
                    text, extra = (arg[0], arg[1]) if isinstance(arg, list) else (arg, {})
                    for placeholder in SUB_PLACEHOLDER.findall(text):
                        name = placeholder.split(".")[0]
                        if not placeholder.startswith("!") and name not in extra:
                            link(name, owner)
                    return walk(extra, owner)
                if op == "If":
                    return walk(arg[1] if truth({"Condition": arg[0]}, values, conds) else arg[2], owner)
            for item in node.values():
                walk(item, owner)

    for name, body in resources.items():
        walk({k: v for k, v in body.items() if k not in ("Type", "Condition")}, name)
        depends = body.get("DependsOn", [])
        for target in [depends] if isinstance(depends, str) else depends:
            link(target, name)
    for name, body in outputs.items():
        walk([body.get("Value"), body.get("Export")], name)
    return resources, outputs


def params(**overrides):
    """Valid base parameters; a value of None omits the key."""
    base = {"RDSMasterUsername": "postgres", "DocumentDBMasterUsername": "docdbadmin"}
    base.update(overrides)
    return {key: value for key, value in base.items() if value is not None}


def reason(supplied):
    try:
        render(supplied)
    except Rejected as exc:
        return str(exc)
    raise AssertionError(f"accepted, but must be rejected: {supplied}")


def accepted(supplied):
    try:
        return render(supplied)
    except Rejected as exc:
        raise AssertionError(f"rejected ({exc}), but must be accepted: {supplied}") from exc


def getatt(value):
    assert set(value) == {"GetAtt"}, value
    arg = value["GetAtt"]
    return arg if isinstance(arg, str) else ".".join(arg)


def changed(left, right):
    return {name for name in left.keys() | right.keys() if left.get(name) != right.get(name)}


def mq_on(**overrides):
    return params(AmazonMQAdminUsername="mqadmin", **overrides)


def mq_off(**overrides):
    return params(EnableAmazonMQ="false", **overrides)


def check_evaluator_can_fail():
    def doc(condition=None):
        output = {"Value": {"Fn::GetAtt": "Thing.Arn"}}
        if condition:
            output["Condition"] = condition
        return {
            "Parameters": {"Need": {"Type": "String"}, "Mode": {"Type": "String", "Default": "x"}},
            "Rules": {
                "ModeIsX": {
                    "Assertions": [
                        {"Assert": {"Fn::Equals": [{"Ref": "Mode"}, "x"]}, "AssertDescription": "Mode must be x"}
                    ]
                }
            },
            "Conditions": {"On": {"Fn::Equals": [{"Ref": "Mode"}, "y"]}},
            "Resources": {"Thing": {"Type": "AWS::X::Y", "Condition": "On", "Properties": {}}},
            "Outputs": {"Out": output},
        }

    def refused(supplied, template, needle):
        try:
            render(supplied, template)
        except Rejected as exc:
            assert needle in str(exc), f"{supplied}: rejected for another reason: {exc}"
        else:
            raise AssertionError(f"evaluator accepted {supplied} ({needle})")

    ok = {"Need": "1"}
    refused({"Need": "1", "Nope": "1"}, doc("On"), "not in the template")
    refused({}, doc("On"), "no value")
    refused({"Need": "1", "Mode": "z"}, doc("On"), "Mode must be x")
    assert render(ok, doc("On")) == ({}, {}), "conditioned output on a removed resource must vanish with it"
    for value in (
        {"GetAtt": "Thing.Arn"},
        {"GetAtt": ["Thing", "Arn"]},
        {"Ref": "Thing"},
        {"Sub": "x-${Thing.Arn}"},
        {"Sub": ["${a}-${Thing}", {"a": "1"}]},
    ):
        template = doc()
        template["Outputs"]["Out"]["Value"] = value
        refused(ok, template, "unresolved dependency")
    template = doc()
    template["Outputs"]["Out"]["Value"] = {"Sub": ["${Thing}", {"Thing": "literal"}]}
    assert render(ok, template)[1], "a Sub variable shadows the resource name"
    template = doc()
    template["Resources"]["Other"] = {"Type": "AWS::X::Y", "DependsOn": "Thing"}
    refused(ok, template, "unresolved dependency")


def check_enable_parameter_contract():
    doc = load_template()
    assert "EnableAmazonMQ" in doc["Parameters"], "the template has no EnableAmazonMQ parameter"
    spec = doc["Parameters"]["EnableAmazonMQ"]
    assert spec["Type"] == "String", spec
    assert spec["Default"] == "true", spec
    assert spec["AllowedValues"] == ["true", "false"], spec
    assert spec.get("Description"), "EnableAmazonMQ has no Description"
    interface = doc["Metadata"]["AWS::CloudFormation::Interface"]
    groups = [g for g in interface["ParameterGroups"] if "AmazonMQAdminUsername" in g["Parameters"]]
    assert len(groups) == 1, "AmazonMQAdminUsername must sit in exactly one parameter group"
    assert "EnableAmazonMQ" in groups[0]["Parameters"], "EnableAmazonMQ is not beside AmazonMQAdminUsername"
    assert "EnableAmazonMQ" in interface["ParameterLabels"], "EnableAmazonMQ has no ParameterLabels entry"


def check_admin_username_contract():
    spec = load_template()["Parameters"]["AmazonMQAdminUsername"]
    assert spec["Type"] == "String", spec
    assert spec.get("NoEcho") is True, "AmazonMQAdminUsername lost NoEcho"
    assert spec.get("MaxLength") == 100, spec


def check_broker_by_default():
    omitted = accepted(mq_on())
    explicit = accepted(mq_on(EnableAmazonMQ="true"))
    assert omitted == explicit, "omitting EnableAmazonMQ must equal true"
    resources, outputs = omitted
    stack = resources["AmazonMQStack"]
    assert stack["Type"] == "AWS::CloudFormation::Stack", stack
    assert "amazonmq.yaml" in json.dumps(stack["Properties"]["TemplateURL"]), stack
    assert stack["Properties"]["Parameters"]["AdminUsername"] == {"Ref": "AmazonMQAdminUsername"}, stack
    for name, attribute in (
        ("AmazonMQEndpoint", "BrokerEndpoint"),
        ("AmazonMQKMSKeyArn", "KMSKeyArn"),
        ("AmazonMQSecretArn", "SecretArn"),
    ):
        assert name in outputs, f"{name} missing with the broker on"
        assert getatt(outputs[name]["Value"]) == f"AmazonMQStack.Outputs.{attribute}", outputs[name]
        assert outputs[name]["Export"]["Name"] == {"Sub": f"${{AWS::StackName}}-{name}"}, outputs[name]


def check_disabled_skips_broker():
    for username in (None, "", "mqadmin"):
        resources, outputs = accepted(mq_off(AmazonMQAdminUsername=username))
        assert "RDSStack" in resources, "the disabled render is empty"
        for name, body in resources.items():
            assert not name.startswith("AmazonMQ"), f"{name} kept with the broker off"
            url = json.dumps(body.get("Properties", {}).get("TemplateURL"))
            assert "amazonmq.yaml" not in url, f"{name} still deploys amazonmq.yaml"
        for name, body in outputs.items():
            assert not name.startswith("AmazonMQ"), f"output {name} kept with the broker off"
            assert "AmazonMQ" not in json.dumps(body.get("Export")), f"output {name} still exports AmazonMQ"


def check_disabled_keeps_other_services():
    off_resources, off_outputs = accepted(mq_off())
    on_resources, on_outputs = accepted(mq_on())
    assert set(off_resources) == set(on_resources) - {"AmazonMQStack"}, "resource set differs beyond AmazonMQStack"
    assert set(off_outputs) == set(on_outputs) - MQ_OUTPUTS, "output set differs beyond the AmazonMQ outputs"
    assert {"RDSStack", "DocumentDBStack", "ElastiCacheStack"} <= set(off_resources)
    for name, body in off_resources.items():
        assert body == on_resources[name], f"{name} changed with the broker off"
    for name, body in off_outputs.items():
        assert body == on_outputs[name], f"output {name} changed with the broker off"


def check_msk_is_independent():
    def case(msk, mq):
        return accepted(mq_on(EnableMSK=msk, EnableAmazonMQ=mq) if mq == "true" else mq_off(EnableMSK=msk))

    for msk in ("true", "false"):
        for mq in ("true", "false"):
            case(msk, mq)
    resources, outputs = case("true", "false")
    assert "MSKStack" in resources and MSK_OUTPUTS <= set(outputs), "MSK missing with the broker off"
    assert not [n for n in list(resources) + list(outputs) if n.startswith("AmazonMQ")]
    for mq in ("true", "false"):
        (res_a, out_a), (res_b, out_b) = case("false", mq), case("true", mq)
        assert changed(res_a, res_b) == {"MSKStack"}, changed(res_a, res_b)
        assert changed(out_a, out_b) == MSK_OUTPUTS, changed(out_a, out_b)
    for msk in ("true", "false"):
        (res_a, out_a), (res_b, out_b) = case(msk, "true"), case(msk, "false")
        assert changed(res_a, res_b) == {"AmazonMQStack"}, changed(res_a, res_b)
        assert changed(out_a, out_b) == MQ_OUTPUTS, changed(out_a, out_b)


def check_admin_required_with_broker():
    for enable in (None, "true"):
        for username in (None, ""):
            message = reason(params(EnableAmazonMQ=enable, AmazonMQAdminUsername=username))
            assert "AmazonMQAdminUsername" in message, f"rejected without naming the username: {message}"


def check_invalid_enable_value_rejected():
    for value in ("yes", "TRUE", "False", "1", ""):
        reason(mq_on(EnableAmazonMQ=value))


def check_admin_format_in_both_modes():
    good = ("a", "mqadmin", "Mq_Admin_01", "a" * 100)
    bad = ("a" * 101, "1admin", "_admin", "mq-admin", "mq admin", "mqadm\u00edn", "\u00e1dmin", "mqadmin\n")
    for enable in (None, "true", "false"):
        for username in good:
            accepted(params(EnableAmazonMQ=enable, AmazonMQAdminUsername=username))
        for username in bad:
            reason(params(EnableAmazonMQ=enable, AmazonMQAdminUsername=username))


CHECKS = (
    check_evaluator_can_fail,
    check_enable_parameter_contract,
    check_admin_username_contract,
    check_broker_by_default,
    check_disabled_skips_broker,
    check_disabled_keeps_other_services,
    check_msk_is_independent,
    check_admin_required_with_broker,
    check_invalid_enable_value_rejected,
    check_admin_format_in_both_modes,
)


def main():
    for check in CHECKS:
        check()
        print(f"  [PASS] {check.__name__}")
    print(f"midaz amazonmq: {len(CHECKS)}/{len(CHECKS)} checks passed")
    return 0


if __name__ == "__main__":
    sys.exit(main())
