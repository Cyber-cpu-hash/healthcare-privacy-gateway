def mask_phi(text: str, entities: list):
    """Mask each overlapping group once, covering its entire original span."""
    groups = []
    for entity in sorted(entities, key=lambda item: (item["start"], item["end"])):
        start, end = entity["start"], entity["end"]
        if not 0 <= start < end <= len(text):
            raise ValueError("PHI span must be within the original text")

        # Prefer the widest detection's label, then confidence and entity name
        # to keep the result independent of analyzer result ordering.
        rank = (end - start, entity.get("score", 0), entity["entity_type"])
        if groups and start < groups[-1]["end"]:
            group = groups[-1]
            group["end"] = max(group["end"], end)
            if rank > group["rank"]:
                group["rank"] = rank
                group["entity_type"] = entity["entity_type"]
        else:
            groups.append({
                "start": start,
                "end": end,
                "entity_type": entity["entity_type"],
                "rank": rank,
            })

    masked_text = text
    counters = {}
    for group in reversed(groups):
        entity_type = group["entity_type"]
        counters[entity_type] = counters.get(entity_type, 0) + 1
        replacement = f"[{entity_type}_{counters[entity_type]:03}]"
        masked_text = (
            masked_text[:group["start"]] + replacement + masked_text[group["end"]:]
        )
    return masked_text
