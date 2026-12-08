"""Build commit-script inputs from the supplied QoS fixture (not a general Junos parser)."""

import argparse
import copy
from pathlib import Path
import xml.etree.ElementTree as ET


KEY = dict(interface="interface-id", scheduler="sequence", input="id", term="id")
CASES = ("create", "delete-qos", "wred-invalid", "ifl-output", "profile-create",
         "profile-invalid", "profile-delete", "profile-queue-delete", "rewrite",
         "scheduler-weight", "scheduler-queue", "bind-strict", "profile-bind",
         "scheduler-modify", "interface-delete")


def configuration(path, limit):
    root = ET.Element("configuration")
    stack = [root]
    for line in path.read_text().splitlines():
        line = line.strip()
        if line == "}":
            stack.pop()
        elif line == "openconfig-qos:qos {":
            stack.append(ET.SubElement(root, "qos", xmlns="http://openconfig.net/yang/qos"))
        elif line.endswith(" {"):
            name, *key = line[:-2].split()
            node = ET.SubElement(stack[-1], name)
            if key:
                key_tag = "type" if name == "classifier" and stack[-2].tag == "input" else KEY.get(name, "name")
                ET.SubElement(node, key_tag).text, = key
            stack.append(node)
        elif line.endswith(";"):
            name, value = line[:-1].split(None, 1)
            values = value[1:-1].split() if value.startswith("[") else [value]
            for item in values:
                ET.SubElement(stack[-1], name).text = item
        else:
            raise ValueError("Unsupported fixture line: " + line)
    if stack != [root]:
        raise ValueError("Unbalanced fixture")
    interfaces = root.find("qos/interfaces")
    for interface in list(interfaces)[limit:]:
        interfaces.remove(interface)
    return root


def build(path, limit, case):
    full = configuration(path, limit)
    delta = copy.deepcopy(full)
    committed = None
    if case == "delete-qos":
        full.clear()
        delta.find("qos").clear()
        delta.find("qos").attrib.update(xmlns="http://openconfig.net/yang/qos", operation="delete")
    elif case == "wred-invalid":
        for tree in (delta, full):
            tree.find(".//min-threshold-percent").text = "3"
    elif case == "ifl-output":
        for tree in (delta, full):
            physical, logical = list(tree.find("qos/interfaces"))[:2]
            logical.append(copy.deepcopy(physical.find("output")))
    elif case == "rewrite":
        for tree in (delta, full):
            for classifier in tree.findall("qos/classifiers/classifier"):
                actions = classifier.find("terms/term/actions")
                ET.SubElement(ET.SubElement(ET.SubElement(actions, "remark"), "config"), "set-dscp").text = "12"
    elif case in ("scheduler-weight", "scheduler-queue"):
        for tree in (delta, full):
            input_config = tree.findall(".//scheduler/inputs/input/config")[1]
            input_config.find("weight" if case == "scheduler-weight" else "queue").text = (
                "101" if case == "scheduler-weight" else "6")
    elif case == "scheduler-modify":
        committed = copy.deepcopy(full)
        full.findall(".//scheduler/inputs/input/config/weight")[1].text = "9"
        delta.find("qos").clear()
        delta.find("qos").set("xmlns", "http://openconfig.net/yang/qos")
        delta.find("qos").append(ET.fromstring("""<scheduler-policies><scheduler-policy>
          <name>scheduler</name><schedulers><scheduler><sequence>1</sequence><inputs><input>
          <id>AF1</id><config><weight operation="create" delete_value="4">9</weight></config>
          </input></inputs></scheduler></schedulers></scheduler-policy></scheduler-policies>"""))
    elif case == "interface-delete":
        committed = copy.deepcopy(full)
        interface = full.find("qos/interfaces/interface")
        full.find("qos/interfaces").remove(interface)
        qos = delta.find("qos")
        del qos[:]
        for node in interface.iter():
            node.set("operation", "delete")
        ET.SubElement(qos, "interfaces").append(interface)
    elif case.startswith("profile-") or case == "bind-strict":
        profile = ET.fromstring("""<buffer-allocation-profile><name>fixture</name>
          <config><name>fixture</name></config><queues><queue><name>0</name><config>
          <name>0</name><use-shared-buffer>true</use-shared-buffer>
          <shared-buffer-limit-type>STATIC</shared-buffer-limit-type>
          <static-shared-buffer-limit-temporal>100</static-shared-buffer-limit-temporal>
          </config></queue></queues></buffer-allocation-profile>""")
        for tree in (delta, full):
            qos = tree.find("qos")
            if tree is delta and case not in ("profile-bind", "bind-strict"):
                del qos[:]
            profiles = ET.SubElement(qos, "buffer-allocation-profiles")
            node = copy.deepcopy(profile)
            profiles.append(node)
            queue = node.find("queues/queue")
            if case in ("profile-bind", "bind-strict"):
                output = qos.find("interfaces/interface/output")
                ET.SubElement(ET.SubElement(output, "config"), "buffer-allocation-profile").text = "fixture"
                if case == "profile-bind":
                    config = qos.find(".//scheduler/config")
                    config.remove(config.find("priority"))
            if case == "profile-invalid":
                queue.find("config/use-shared-buffer").text = "false"
            elif case == "profile-delete":
                if tree is full:
                    profiles.remove(node)
                else:
                    node.set("operation", "delete")
            elif case == "profile-queue-delete":
                if tree is full:
                    node.find("queues").remove(queue)
                else:
                    queue.set("operation", "delete")
    operation = "delete" if "delete" in case else "create"
    delta.set("operation", operation)
    if operation == "create" and case != "scheduler-modify":
        for node in delta.iter():
            node.set("operation", operation)
    doc = ET.Element("commit-script-input")
    ET.SubElement(ET.SubElement(doc, "junos-context"), "product").text = "ptx10008"
    doc.append(delta)
    ET.SubElement(doc, "full-configuration").append(full)
    if committed is not None:
        ET.SubElement(doc, "fixture-committed").append(committed)
    return ET.ElementTree(doc)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("case", choices=CASES)
    parser.add_argument("output", type=Path)
    parser.add_argument("--interfaces", type=int, default=2)
    args = parser.parse_args()
    if not 2 <= args.interfaces <= 530:
        parser.error("--interfaces must be between 2 and 530 for this fixture")
    build(Path(__file__).with_name("oc_qos_pr_fixed.conf"), args.interfaces, args.case).write(
        args.output, encoding="utf-8", xml_declaration=True)
