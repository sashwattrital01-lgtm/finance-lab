"""Train a small GraphSAGE baseline on synthetic networks and export plain numerical weights."""

import json
import random
from datetime import UTC, datetime, timedelta
from typing import Any

import numpy as np
import torch
from sklearn.metrics import average_precision_score
from torch_geometric.data import Batch, Data
from torch_geometric.nn import SAGEConv

from finance_lab import DATA
from finance_lab.rings import network, node_inputs, rank


def simulate(seed):
    rng = random.Random(seed)
    users = [f"A{i:03d}" for i in range(50)]
    rows = []
    flagged = set()

    def add(a, b, start, usd):
        rows.append(
            dict(
                id=f"T{len(rows):04d}",
                source=a,
                target=b,
                time=(datetime(2025, 1, 2, tzinfo=UTC) + timedelta(minutes=start)).isoformat(),
                usd=round(usd, 2),
            )
        )

    for _ in range(rng.randint(55, 110)):
        add(*rng.sample(users, 2), rng.randrange(7200), rng.uniform(40, 14000))
    # Both benign and seeded suspicious accounts can have a high turnover ratio.
    for _ in range(5):
        a, b, c = rng.sample(users, 3)
        x = rng.uniform(500, 10000)
        add(a, b, 45, x)
        add(b, c, 105, x * 0.98)
    for k in range(3):
        chain = [f"R{k}{j}" for j in range(rng.randint(3, 5))]
        flagged.update(chain)
        t = rng.randrange(1200)
        x = rng.uniform(900, 11000)
        for a, b in zip(chain, chain[1:] + chain[:1], strict=True):
            add(a, b, t, x)
            x *= rng.uniform(0.95, 1)
            t += rng.randint(5, 200)
            if rng.random() < 0.45:
                add(rng.choice(users), a, rng.randrange(7200), rng.uniform(100, 3000))
    # Matched negative controls can also be isolated, low-degree relay accounts.
    for _ in range(5):
        a, b = rng.sample(users, 2)
        bridge = f"B{_}"
        x = rng.uniform(900, 11000)
        add(a, bridge, 90, x)
        add(bridge, b, 180, x * 0.98)
    graph = network(rows)
    names, x, edges = node_inputs(graph)
    return graph, Data(
        x=torch.tensor(x),
        edge_index=torch.tensor(edges),
        y=torch.tensor([float(n in flagged) for n in names]),
    )


class Model(torch.nn.Module):
    def __init__(self):
        super().__init__()
        self.conv = SAGEConv(5, 12)  # ty: ignore[abstract-class-instantiation]  # PyG implements edge_update dynamically.
        self.linear = torch.nn.Linear(12, 1)

    def forward(self, b):
        return self.linear(self.conv(b.x, b.edge_index).relu()).flatten()


def train():
    torch.manual_seed(17)
    torch.set_num_threads(2)
    train: Any = Batch.from_data_list([simulate(i)[1] for i in range(48)])
    held: Any = Batch.from_data_list([simulate(i)[1] for i in range(100, 116)])
    model = Model()
    opt = torch.optim.Adam(model.parameters(), lr=0.025)
    for _ in range(100):
        opt.zero_grad()
        loss = torch.nn.functional.binary_cross_entropy_with_logits(model(train), train.y)
        loss.backward()
        opt.step()
    with torch.no_grad():
        scores = model(held).sigmoid().numpy()
        weights = dict(
            root=model.conv.lin_r.weight.tolist(),
            neighbor=model.conv.lin_l.weight.tolist(),
            bias=model.conv.lin_l.bias.tolist(),
            output=model.linear.weight[0].tolist(),
            offset=model.linear.bias.item(),
            synthetic_ap=average_precision_score(held.y.numpy(), scores),
            prevalence=held.y.mean().item(),
            validation_graphs=16,
        )
        example, b = simulate(155)
        np.testing.assert_allclose(
            list(rank(example, weights).values()), model(b).sigmoid().numpy(), atol=2e-6
        )
    (DATA / "graph_model.json").write_text(json.dumps(weights, indent=2) + "\n")
    print("Synthetic validation AP", weights["synthetic_ap"], "prevalence", weights["prevalence"])


if __name__ == "__main__":
    train()
