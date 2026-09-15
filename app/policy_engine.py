def evaluate_policy(
    confidentiality: str,
    sensitivity: list
):

    if confidentiality == "V":
        return "BLOCK"

    if confidentiality == "R":
        return "MASK"

    return "ALLOW"