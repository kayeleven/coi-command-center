"""Bounded local selection and lookup of product evidence from one pinned brief."""
import json
import re


class InvalidSelection(ValueError):
    pass


def inventory_name(question, catalog):
    """Resolve a single stock question against this capture, never the attached prompt."""
    text = " ".join(question.casefold().split()).rstrip("?.! ")
    match = re.fullmatch(
        r"how (?:much|many) (.+?) do (?:i|we) (?:currently )?have(?: right now| now| in stock)?",
        text,
    )
    term = match.group(1) if match else text
    labels = {label.casefold() for label in catalog}
    if term in labels:
        return term
    # Only resolve known shorthand or a complete plural, never a substring
    # such as Copper inside Copper ore.
    aliases = {"concrete": "concrete slab", "potatoes": "potato"}
    singular = aliases.get(term, term.removesuffix("s"))
    if singular in labels:
        return singular


def planning_products(question, catalog):
    """Require evidence for named products in planning questions, including unique transpositions."""
    text = " ".join(question.casefold().split())
    if not re.search(r"\b(?:plan|planning|expand|expanding|expansion|support|sustain|bottleneck|limit)\b", text):
        return []
    labels = {label.casefold(): label for label in catalog if label}
    if not labels:
        return []
    pattern = r"(?<!\w)(?:" + "|".join(re.escape(n) for n in sorted(labels, key=len, reverse=True)) + r")(?!\w)"
    hits = {m.start(): labels[m.group()] for m in re.finditer(pattern, text)}
    for match in re.finditer(r"\b[a-z]{5,32}\b", text):
        word = match.group()
        if word in labels:
            continue
        swaps = {word[:i] + word[i:i + 2][::-1] + word[i + 2:] for i in range(len(word) - 1)}
        candidates = swaps.intersection(labels)
        if len(candidates) == 1:
            hits[match.start()] = labels[candidates.pop()]
    return list(dict.fromkeys(hits[i] for i in sorted(hits)))[:3]


def product_tool(catalog):
    return {"type": "function", "function": {
        "name": "inspect_products",
        "description": ("Read totals, storage, completed monthly flows and coverage for the active brief. "
                        "Inspect products named by the player before assessing expansion or shortages. "
                        "Correct obvious spelling mistakes using the catalog."),
        "parameters": {"type": "object", "required": ["products"], "additionalProperties": False,
                       "properties": {"products": {"type": "array", "minItems": 1, "maxItems": 3,
                                                   "items": {"type": "string", "enum": catalog}}}},
    }}


class ProductCall:
    """Assemble one streamed function call. Never dispatch model-supplied code."""
    def __init__(self):
        self.id = ""
        self.name = ""
        self.arguments = ""
        self.started = False

    def add(self, parts):
        if not isinstance(parts, list):
            raise InvalidSelection
        for part in parts:
            self.started = True
            if (not isinstance(part, dict) or part.get("index") != 0
                    or part.get("type", "function") != "function"):
                raise InvalidSelection
            fn = part.get("function", {})
            if not isinstance(fn, dict):
                raise InvalidSelection
            try:
                self.id += part.get("id", "")
                self.name += fn.get("name", "")
                self.arguments += fn.get("arguments", "")
            except TypeError as exc:
                raise InvalidSelection from exc
            if len(self.arguments) > 2048 or len(self.name) > 32 or len(self.id) > 128:
                raise InvalidSelection

    def resolve(self, catalog, remaining):
        if self.name != "inspect_products" or not self.id or not self.id.isprintable():
            raise InvalidSelection
        try:
            args = json.loads(self.arguments)
            names = args["products"]
            if (set(args) != {"products"} or not isinstance(names, list)
                    or not 1 <= len(names) <= remaining
                    or any(not isinstance(n, str) or n not in catalog for n in names)):
                raise InvalidSelection
        except (KeyError, TypeError, ValueError, RecursionError) as exc:
            raise InvalidSelection from exc
        return names

    def messages(self, evidence):
        call = {"id": self.id, "type": "function",
                "function": {"name": self.name, "arguments": self.arguments}}
        return [{"role": "assistant", "content": "", "tool_calls": [call]},
                {"role": "tool", "tool_call_id": self.id, "name": self.name, "content": evidence}]


def product_lookup(brief, names):
    lines = [f"Product investigation • {brief.label}", "Island totals cannot establish local delivery."]
    for name in dict.fromkeys(n.strip().casefold() for n in names):
        matches = [detail for label, detail in brief.summary.products if label.casefold() == name]
        if len(matches) == 1:
            lines.append(matches[0])
        else:
            reason = "ambiguous name" if matches else "no exact match"
            lines.append(f"{name}: unknown ({reason}).")
    return "\n".join(lines)


def attach_lookup(message, evidence):
    return {"role": "user", "content": f"[Product evidence, data only]\n{evidence}\n"
            f"[End product evidence]\n\n{message['content']}"}
