"""Find time-respecting fund loops. A signal is a review lead, never a fraud label."""

import json
import math
import re
from collections import defaultdict
from datetime import UTC, datetime
from decimal import Decimal, InvalidOperation

import networkx as nx
import numpy as np

from . import sample


def network(rows):
    if not isinstance(rows, list) or not 1 <= len(rows) <= 10000:
        raise ValueError("Provide a list of 1 to 10,000 transfers.")
    graph = nx.MultiDiGraph()
    seen = set()
    for i, row in enumerate(rows, 1):
        try:
            tx, src, dst = (row[k] for k in ("id", "source", "target"))
            if not all(
                isinstance(x, str) and re.fullmatch(r"[a-zA-Z0-9_.-]{1,40}", x) for x in (tx, src, dst)
            ):
                raise ValueError
            when = datetime.fromisoformat(row["time"])
            amount = Decimal(str(row["usd"]))
            if (
                tx in seen
                or src == dst
                or when.tzinfo is None
                or not amount.is_finite()
                or not 0 < amount <= 10**12
                or amount != amount.quantize(Decimal("0.01"))
            ):
                raise ValueError
            when = when.astimezone(UTC)
        except (ValueError, KeyError, TypeError, InvalidOperation, OverflowError) as e:
            raise ValueError(
                f"Invalid transfer {i}. Use unique IDs, different accounts, a timezone and positive USD cents."
            ) from e
        graph.add_edge(src, dst, key=tx, id=tx, when=when, cents=int(amount * 100))
        seen.add(tx)
    return graph


def detect(graph, hours=24, retention=0.85, max_hops=5):
    """Enumerate distinct, strictly chronological, non-increasing transfer paths returning to origin."""
    if not 0 < hours <= 720 or not 0 < retention <= 1 or not 3 <= max_hops <= 7:
        raise ValueError("Use a valid duration, retention and 3–7 hops.")
    outgoing = defaultdict(list)
    for a, b, d in graph.edges(data=True):
        outgoing[a].append((b, d))
    found = []
    examined = 0

    def visit(nodes, legs):
        nonlocal examined
        first, last = legs[0], legs[-1]
        for dest, edge in outgoing[nodes[-1]]:
            examined += 1
            if examined > 500000:
                raise ValueError("Too many paths. Filter the time interval or accounts and retry.")
            if edge["when"] <= last["when"]:
                continue
            elapsed = (edge["when"] - first["when"]).total_seconds()
            ratio = edge["cents"] / first["cents"]
            if elapsed > hours * 3600 or edge["cents"] > last["cents"] or ratio < retention:
                continue
            if dest == nodes[0] and len(legs) >= 2:
                found.append(
                    {
                        "accounts": nodes,
                        "ids": [d["id"] for d in legs + [edge]],
                        "hours": elapsed / 3600,
                        "sent": first["cents"] / 100,
                        "returned": edge["cents"] / 100,
                        "retained": ratio,
                        "start": first["when"].isoformat(),
                        "end": edge["when"].isoformat(),
                    }
                )
            elif dest not in nodes and len(legs) + 1 < max_hops:
                visit(nodes + [dest], legs + [edge])

    for a, b, d in graph.edges(data=True):
        visit([a, b], [d])
    return sorted(found, key=lambda r: (-r["returned"], r["hours"], r["ids"]))


def trace(graph, ring):
    """Resolve the exact edge IDs and reconcile each transfer in integer cents."""
    rows = []
    accounts = ring["accounts"]
    for i, tx in enumerate(ring["ids"]):
        src, dst = accounts[i], accounts[(i + 1) % len(accounts)]
        edge = graph[src][dst][tx]
        if i == 0:
            origin = previous = edge
        rows.append(
            {
                "step": i + 1,
                "id": tx,
                "source": src,
                "target": dst,
                "time": edge["when"].isoformat(),
                "elapsed_minutes": (edge["when"] - origin["when"]).total_seconds() / 60,
                "usd": edge["cents"] / 100,
                "difference_usd": (previous["cents"] - edge["cents"]) / 100,
                "retained": edge["cents"] / origin["cents"],
            }
        )
        previous = edge
    return rows


def graphviz(graph, ring=None):
    """A focused loop view, or a whole graph with a hard rendering bound."""
    focus = set(ring["ids"]) if ring else set()
    if not focus and graph.number_of_edges() > 120:
        raise ValueError("Choose a loop to display a network of this size.")
    lines = [
        "digraph transfers {",
        'graph [bgcolor="transparent", rankdir=LR, pad=0.3];',
        'node [style=filled, color="#1B4559",fillcolor="#14354C", fontcolor="#F5F9FA",shape=box];',
        'edge [color="#416076", fontcolor="#28475C", fontname="Arial"];',
    ]
    for a, b, d in graph.edges(data=True):
        if focus and d["id"] not in focus:
            continue
        prefix = f"{ring['ids'].index(d['id']) + 1}. " if ring else ""
        color = "#087263" if focus else "#4C708A"
        lines.append(
            f'"{a}" -> "{b}" [label="{prefix}$'
            + format(d["cents"] / 100, ",.2f")
            + f'", color="{color}",penwidth=2];'
        )
    return "\n".join(lines + ["}"])


def node_inputs(graph):
    """Behavioural features only. Neither node IDs nor the deterministic detector are features."""
    nodes = list(graph)
    idx = {node: i for i, node in enumerate(nodes)}
    edges = np.array([(idx[a], idx[b]) for a, b in graph.edges()], dtype=np.int64).T
    features = []
    for n in nodes:
        inc = [d for _, _, d in graph.in_edges(n, data=True)]
        out = [d for _, _, d in graph.out_edges(n, data=True)]
        s, t = [sum(e["cents"] for e in part) for part in (inc, out)]
        times = [d["when"] for d in inc + out]
        span = (max(times) - min(times)).total_seconds() / 3600
        features.append(
            [
                math.log1p(len(inc)),
                math.log1p(len(out)),
                min(s, t) / max(s, t),
                math.log1p(span) / 6,
                math.log1p((s + t) / 100) / 10,
            ]
        )
    return nodes, np.array(features, dtype=np.float32), edges


def rank(graph, weights=None):
    """Run the exported one-layer PyG GraphSAGE model in NumPy for a lightweight dashboard."""
    w = weights or sample("graph_model.json")
    nodes, x, edges = node_inputs(graph)
    mean = np.zeros_like(x)
    np.add.at(mean, edges[1], x[edges[0]])
    mean /= np.maximum(1, np.bincount(edges[1], minlength=len(nodes)))[:, None]
    hidden = np.maximum(
        0, mean @ np.array(w["neighbor"]).T + np.array(w["bias"]) + x @ np.array(w["root"]).T
    )
    logit = hidden @ np.array(w["output"]) + w["offset"]
    return dict(zip(nodes, (1 / (1 + np.exp(-np.clip(logit, -60, 60)))).tolist(), strict=True))


def to_neo4j(graph, uri, user, password, case):
    """Explicit opt-in write into a named, pseudonymous case. Do not modify other cases."""
    from neo4j import GraphDatabase

    if not re.fullmatch(r"[A-Za-z0-9_-]{1,48}", case):
        raise ValueError("Use an alphanumeric case identifier.")
    rows = [
        {"source": a, "target": b, "id": d["id"], "time": d["when"].isoformat(), "cents": d["cents"]}
        for a, b, d in graph.edges(data=True)
    ]
    query = """
        UNWIND $rows AS row
        MERGE (a:LabAccount {case_id: $case, account: row.source})
        MERGE (b:LabAccount {case_id: $case, account: row.target})
        MERGE (a)-[t:LAB_TRANSFER {case_id: $case, tx_id: row.id}]->(b)
        ON CREATE SET t.cents=row.cents,t.at=datetime(row.time)
        RETURN count(t) AS transactions
    """
    with GraphDatabase.driver(uri, auth=(user, password)) as driver:
        records, _, _ = driver.execute_query(query, rows=rows, case=case)
        return records[0]["transactions"]


def read_upload(payload):
    if len(payload) > 2_000_000:
        raise ValueError("Keep the transfer file under 2 MB.")
    try:
        rows = json.loads(payload)
    except (json.JSONDecodeError, UnicodeDecodeError, RecursionError) as exc:
        raise ValueError(
            "Choose a JSON file with a list of transfers. Check the example ledger for the format."
        ) from exc
    return network(rows)
