import re


def normalize_book_reference(value: str) -> str:
    reference = re.sub(r"[\s-]", "", value).upper()
    if re.fullmatch(r"[0-9]{9}[0-9X]", reference):
        digits = [int(digit) for digit in reference[:9]]
        digits.append(10 if reference[-1] == "X" else int(reference[-1]))
        if (
            sum(digit * weight for digit, weight in zip(digits, range(10, 0, -1))) % 11
            == 0
        ):
            return reference
    elif re.fullmatch(r"(?:[0-9]{8}|[0-9]{13})", reference):
        if (
            sum(
                int(digit) * (3 if position % 2 else 1)
                for position, digit in enumerate(reversed(reference))
            )
            % 10
            == 0
        ):
            return reference
    raise ValueError("Saisis un ISBN ou EAN valide avec son chiffre de contrôle.")
