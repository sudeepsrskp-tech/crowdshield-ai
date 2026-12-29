"""NetworkX bipartite donor-campaign relationship analyzer for investigative leads."""

from collections import defaultdict
from typing import Any

import networkx as nx

import currency as cur_helper


def analyze_campaign_network(
    *,
    target_campaign_id: int,
    target_creator_id: int,
    donations: list[dict[str, Any]],
) -> dict[str, Any]:
    """Build a donor <-> campaign NetworkX graph from non-PII IDs and summarize structural leads.

    Each row in `donations` is expected to contain:
      - campaign_id (int)
      - donor_id (int)
      - amount (float)
      - currency (str, optional -> defaults 'INR')
    Graph connections are exploratory leads only and never prove fraud or wrongdoing.
    """
    graph = nx.Graph()
    target_node = f"campaign:{int(target_campaign_id)}"
    graph.add_node(target_node, kind="campaign", campaign_id=int(target_campaign_id))

    donor_totals_on_target: dict[int, float] = defaultdict(float)
    self_donation_count = 0
    self_donation_inr = 0.0
    target_donation_count = 0
    target_total_inr = 0.0

    # Track which campaigns each donor funded across the dataset
    campaigns_by_donor: dict[int, set[int]] = defaultdict(set)

    for row in donations:
        camp_id = int(row["campaign_id"])
        donor_id = int(row["donor_id"])
        curr = cur_helper.normalize_currency(row.get("currency"), "INR")
        amount_inr = float(cur_helper.to_inr(float(row.get("amount") or 0.0), curr))

        c_node = f"campaign:{camp_id}"
        d_node = f"donor:{donor_id}"
        graph.add_node(c_node, kind="campaign", campaign_id=camp_id)
        graph.add_node(d_node, kind="donor", donor_id=donor_id)

        if graph.has_edge(d_node, c_node):
            graph[d_node][c_node]["weight_inr"] += amount_inr
            graph[d_node][c_node]["tx_count"] += 1
        else:
            graph.add_edge(d_node, c_node, weight_inr=amount_inr, tx_count=1)

        campaigns_by_donor[donor_id].add(camp_id)

        if camp_id == int(target_campaign_id):
            target_donation_count += 1
            target_total_inr += amount_inr
            donor_totals_on_target[donor_id] += amount_inr
            if donor_id == int(target_creator_id):
                self_donation_count += 1
                self_donation_inr += amount_inr

    component = nx.node_connected_component(graph, target_node)
    unique_donors = len(donor_totals_on_target)
    top_donor_inr = max(donor_totals_on_target.values(), default=0.0)
    concentration_ratio = round(top_donor_inr / target_total_inr, 4) if target_total_inr > 0 else 0.0

    # Count shared donors linking the target campaign to other campaigns
    shared_campaign_counts: dict[int, int] = defaultdict(int)
    for donor_id in donor_totals_on_target:
        for linked_camp_id in campaigns_by_donor[donor_id]:
            if linked_camp_id != int(target_campaign_id):
                shared_campaign_counts[linked_camp_id] += 1

    shared_donor_campaigns = sorted(
        [
            {"campaign_id": cid, "shared_donors": cnt}
            for cid, cnt in shared_campaign_counts.items()
            if cnt >= 2
        ],
        key=lambda item: (-item["shared_donors"], item["campaign_id"]),
    )

    graph_signals: list[str] = []
    if self_donation_count > 0:
        graph_signals.append("SELF_DONATION_PATTERN")
    if unique_donors >= 2 and concentration_ratio >= 0.80:
        graph_signals.append("HIGH_DONOR_CONCENTRATION")
    if shared_donor_campaigns:
        graph_signals.append("SHARED_DONOR_CLUSTER")

    return {
        "campaign_id": int(target_campaign_id),
        "unique_donors": unique_donors,
        "donation_count": target_donation_count,
        "total_inr": round(target_total_inr, 2),
        "connected_component_nodes": len(component),
        "donor_concentration_ratio": concentration_ratio,
        "self_donation_count": self_donation_count,
        "self_donation_inr": round(self_donation_inr, 2),
        "shared_donor_campaigns": shared_donor_campaigns,
        "graph_signals": graph_signals,
        "disclaimer": (
            "Graph links highlight structural patterns for admin review; shared donors often have "
            "innocent explanations (family or community groups) and never prove fraud."
        ),
    }
