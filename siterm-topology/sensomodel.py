#!/usr/bin/env python3
"""Read a SENSE-O network model (MRML over NML) and turn it into a topology.

The models the SiteRM frontends store are Turtle (sometimes N-Triples) and describe
the site: its nodes, their ports, the links between ports (nml:isAlias), the capacity
of every port and the VLAN ranges it offers.

Only the part of the vocabulary the topology needs is read; the rest (lifetimes,
addresses, routes) is ignored.
"""

import re

# The predicates the topology is built from.
NML = "http://schemas.ogf.org/nml/2013/03/base#"
MRS = "http://schemas.ogf.org/mrs/2013/12/topology#"
RDF = "http://www.w3.org/1999/02/22-rdf-syntax-ns#"

# A port URI carries its children as suffixes: a connection, a policy, a VLAN sub-port, a
# service and a lifetime. The parent port is the URI without them.
CHILD_SUFFIX = re.compile(r":(?:conn|vt|vlanport|service|lifetime)\+[^:]*$")

# The unit of a capacity, as published by the model.
UNIT_FACTORS = {"K": 1000, "M": 1000000, "G": 1000000000, "T": 1000000000000}  # "mbit", "gbit", "bit"

# A node URI is the model URI without its ports and services.
NODE_SUFFIX = re.compile(r":(?:port|Port|service|vlanport|conn|vt|lifetime)\+?[^:]*$")


class ModelError(Exception):
    """The model could not be read."""


def _stripAngle(uri):
    """Return the value of an IRI."""
    if uri.startswith("<") and uri.endswith(">"):
        return uri[1:-1]
    return uri


def _number(value):
    """Return the number of a literal, ignoring its type suffix ("99000"^^xsd:long)."""
    value = _unquote(value).split("^^")[0].split("@")[0].strip()
    try:
        return float(value)
    except ValueError:
        return None


def _unquote(literal):
    """Return the value of a literal."""
    literal = literal.strip()
    if len(literal) >= 2 and literal[0] == '"' and literal[-1] == '"':
        literal = literal[1:-1]
    return literal.replace('\\"', '"').replace("\\\\", "\\")


class TurtleParser:
    """A small Turtle and N-Triples parser: prefixes, triples, lists and literals."""

    def __init__(self, text):
        self.text = text
        self.prefixes = {}
        self.triples = []
        self.base = ""

    def parse(self):
        """Read the document and return the triples as (subject, predicate, object) tuples."""
        text = self.text
        if not text.lstrip().startswith("@prefix") and "<" in text and re.search(r"^\S+\s+<[^>]+>\s+", text, re.M):
            self._parseNTriples(text)
        else:
            self._parseTurtle(text)
        return self.triples

    def _resolve(self, token):
        """Return the full IRI of a prefixed name."""
        token = token.strip()
        if token.startswith("<"):
            return _stripAngle(token)
        if token.startswith('"'):
            return _unquote(token)
        if token == "a":
            return RDF + "type"
        if ":" in token:
            prefix, _, name = token.partition(":")
            if prefix + ":" in self.prefixes:
                return self.prefixes[prefix + ":"] + name
        return token

    def _parseNTriples(self, text):
        """Read N-Triples."""
        for line in text.splitlines():
            line = line.strip()
            if not line or line.startswith("#"):
                continue
            match = re.match(r"^(<[^>]+>|_:\S+)\s+<([^>]+)>\s+(<[^>]+>|_:\S+|\".*?\")\s*\.\s*$", line)
            if match:
                self.triples.append((match.group(1), match.group(2), match.group(3)))

    def _parseTurtle(self, text):
        """Read Turtle: prefix declarations, then statements with ; and , lists."""
        for match in re.finditer(r"@prefix\s+([A-Za-z0-9_-]*:)\s*<([^>]*)>\s*\.", text):
            self.prefixes[match.group(1)] = match.group(2)
        for match in re.finditer(r"@base\s*<([^>]*)>\s*\.", text):
            self.base = match.group(1)
        body = re.sub(r"@prefix[^\n]*\n|@base[^\n]*\n", "\n", text)
        for statement in self._statements(body):
            subject, predicate, objects = statement
            for obj in objects:
                self.triples.append((self._resolve(subject), self._resolve(predicate), self._resolve(obj)))

    def _statements(self, text):
        """Yield (subject, predicate, [objects]) for every statement in the text."""
        tokens = self._tokenize(text)
        index = 0
        total = len(tokens)
        while index < total:
            subject = tokens[index]
            index += 1
            while index < total and tokens[index] != ".":
                if tokens[index] in (";", ","):
                    index += 1
                    continue
                predicate = tokens[index]
                index += 1
                objects = []
                while index < total and tokens[index] not in (".", ";"):
                    if tokens[index] == ",":
                        index += 1
                        continue
                    objects.append(tokens[index])
                    index += 1
                if objects:
                    yield subject, predicate, objects
            if index < total:
                index += 1

    def _tokenize(self, text):
        """Split the text into terms, keeping literals and IRIs whole."""
        tokens = []
        index = 0
        length = len(text)
        while index < length:
            char = text[index]
            if char.isspace():
                index += 1
                continue
            if char == "#":
                # A comment runs to the end of the line; it never appears inside an IRI.
                end = text.find("\n", index)
                index = length if end < 0 else end + 1
                continue
            if char in ";,.[":
                if char == "[":
                    # A blank node property list: keep its contents as one term.
                    depth = 1
                    start = index + 1
                    index += 1
                    while index < length and depth:
                        if text[index] == "[":
                            depth += 1
                        elif text[index] == "]":
                            depth -= 1
                        index += 1
                    tokens.append(text[start : index - 1])
                    continue
                tokens.append(char)
                index += 1
                continue
            if char == "<":
                end = text.find(">", index)
                if end < 0:
                    break
                tokens.append(text[index : end + 1])
                index = end + 1
                continue
            if char == '"':
                end = index + 1
                while end < length:
                    if text[end] == "\\":
                        end += 2
                        continue
                    if text[end] == '"':
                        break
                    end += 1
                tokens.append(text[index : end + 1])
                index = end + 1
                continue
            if char == "_":
                end = index
                while end < length and not text[end].isspace() and text[end] not in ";,.[]":
                    end += 1
                tokens.append(text[index:end])
                index = end
                continue
            end = index
            while end < length and not text[end].isspace() and text[end] not in ";,.[]<\"_":
                end += 1
            if end == index:
                end += 1
            tokens.append(text[index:end])
            index = end
        return tokens


def parentPort(uri):
    """Return the port a URI belongs to: the URI without its child suffixes."""
    return CHILD_SUFFIX.sub("", uri)


def parentNode(uri):
    """Return the node a port URI belongs to: the URI without its port name."""
    head, sep, _ = uri.rpartition(":")
    return head if sep else uri


class SiteModel:
    """The devices, ports and links of one model."""

    def __init__(self, triples):
        self.types = {}
        self.subjects = {}
        for subject, predicate, obj in triples:
            if predicate == RDF + "type":
                self.types.setdefault(subject, set()).add(obj)
            self.subjects.setdefault(subject, {}).setdefault(predicate, []).append(obj)
        self.nodes = {}
        self.ports = {}
        self.links = []
        self._collect()

    def _collect(self):
        """Read the nodes, their ports and the links between ports.

        A port is one that sits directly under a node. Its children (a connection, a policy,
        a VLAN sub-port, a service) are VLAN holds, not ports, and their aliases are not links.
        """
        for subject, predicates in self.subjects.items():
            kind = self._kind(subject)
            if kind == "node":
                name = self._first(subject, NML + "name") or subject
                hostname = self._first(subject, NML + "hostname") or name
                self.nodes[subject] = {"name": name, "hostname": hostname, "type": self._nodeType(subject), "ports": []}
        for subject in self.subjects:
            if self._kind(subject) != "port" or not self._isPort(subject):
                continue
            name = self._first(subject, NML + "name") or subject.rsplit(":", 1)[-1]
            self.ports[subject] = {"name": name, "node": self._owner(subject), "capacity": self._capacity(subject), "vlans": self._vlans(subject)}
        seen = set()
        for subject, predicates in self.subjects.items():
            for alias in predicates.get(NML + "isAlias", []):
                alias = _stripAngle(alias)
                left, right = parentPort(subject), parentPort(alias)
                if left not in self.ports and right not in self.ports:
                    continue
                key = tuple(sorted((left, right)))
                if key in seen:
                    continue
                seen.add(key)
                self.links.append({"a": left, "b": right})
        for port in self.ports.values():
            if port["node"] in self.nodes:
                self.nodes[port["node"]]["ports"].append(port)

    def _kind(self, subject):
        """Return "node", "port" or "" for a subject."""
        types = self.types.get(subject, set())
        if NML + "Node" in types:
            return "node"
        if NML + "BidirectionalPort" in types:
            return "port"
        return ""

    def _nodeType(self, subject):
        """Return "switch" or "server" for a node."""
        for typeUri in self.types.get(subject, set()):
            if typeUri.endswith("Switch"):
                return "switch"
        return "server"

    def _isPort(self, subject):
        """Return True when a port sits directly under a node."""
        for node in self.nodes:
            if subject.startswith(node + ":") and ":" not in subject[len(node) + 1 :]:
                return True
        return False

    def _owner(self, subject):
        """Return the node a port belongs to."""
        owner = self._first(subject, NML + "belongsTo")
        if owner:
            return owner
        for node, entry in self.nodes.items():
            if subject.startswith(node + ":"):
                return node
        return parentNode(subject)

    def _capacity(self, subject):
        """Return the capacity of a port in bits per second."""
        total = 0
        for service in self.subjects.get(subject, {}).get(NML + "hasService", []):
            service = _stripAngle(service)
            values = self.subjects.get(service, {})
            unit = (self._first(service, MRS + "unit") or "").strip()
            factor = UNIT_FACTORS.get(unit[:1].upper(), 1) if unit else 1
            for predicate in (MRS + "maximumCapacity", MRS + "availableCapacity", MRS + "individualCapacity"):
                for value in values.get(predicate, []):
                    number = _number(value)
                    if number is not None:
                        total = max(total, int(number * factor))
        return total

    def _vlans(self, subject):
        """Return the VLAN ranges a port offers."""
        ranges = []
        for group in self.subjects.get(subject, {}).get(NML + "hasLabelGroup", []):
            group = _stripAngle(group)
            values = self.subjects.get(group, {}).get(NML + "values", [])
            for value in values:
                ranges.append(_unquote(value))
        return ranges

    def _first(self, subject, predicate):
        """Return the first value of a predicate."""
        values = self.subjects.get(subject, {}).get(predicate)
        if not values:
            return None
        value = values[0]
        return _unquote(value) if value.startswith('"') else _stripAngle(value)


def load(text):
    """Read a model and return it."""
    triples = TurtleParser(text).parse()
    if not triples:
        raise ModelError("the model has no statements")
    return SiteModel(triples)


def devices(model):
    """Return the devices of a model in the SiteRM topology shape.

    A port whose node has no record in this slice (the peer side of a link, often a transit
    device) still becomes a device, so the links between sites stay visible.
    """
    out = {}
    for subject, node in model.nodes.items():
        name = node["hostname"] or node["name"]
        if ":" in name:
            # Some models publish the whole path as the name; the short name is the last part.
            name = name.rsplit(":", 1)[-1]
        out[name] = {"DeviceInfo": {"type": node["type"], "name": name}, "topo": {}}
    for link in model.links:
        left, right = link["a"], link["b"]
        owner = _deviceOf(model, left)
        peer = _deviceOf(model, right)
        if not owner or not peer:
            continue
        # SiteRM states link bandwidth in megabits per second.
        speed = model.ports.get(left, {}).get("capacity") or model.ports.get(right, {}).get("capacity") or 0
        _addLink(out, owner, peer, _portName(model, left), _portName(model, right), speed // 1000000)
    return out


def _deviceOf(model, portUri):
    """Return the device a port belongs to."""
    port = model.ports.get(portUri)
    owner = port["node"] if port else parentNode(portUri)
    if not owner:
        return ""
    if owner in model.nodes:
        node = model.nodes[owner]
        name = node["hostname"] or node["name"]
        return name.rsplit(":", 1)[-1] if ":" in name else name
    return owner.rsplit(":", 1)[-1]


def _portName(model, portUri):
    """Return the name of a port.

    Some models publish the whole path as the name; the short name is the last part of the URI.
    """
    port = model.ports.get(portUri)
    if port and port["name"] and ":" not in port["name"]:
        return port["name"]
    return portUri.rsplit(":", 1)[-1]


def _addLink(devices, owner, peer, port, peerPort, speed):
    """Record one link between two devices."""
    source = devices.setdefault(owner, {"DeviceInfo": {"type": "server", "name": owner}, "topo": {}})
    target = devices.setdefault(peer, {"DeviceInfo": {"type": "server", "name": peer}, "topo": {}})
    source["topo"][port] = {"device": peer, "port": peerPort, "bandwidth": speed}
    target["topo"].setdefault(peerPort, {"device": owner, "port": port, "bandwidth": speed})
