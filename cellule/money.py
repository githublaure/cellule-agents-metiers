"""Montants : calculs en Decimal et en centimes entiers, jamais en flottants binaires."""

from __future__ import annotations

from decimal import Decimal, InvalidOperation


class MontantInvalide(ValueError):
    pass


def to_decimal(value) -> Decimal:
    """Convertit une valeur JSON (int, str ou float issu du JSON) en Decimal exact."""
    if isinstance(value, bool) or value is None:
        raise MontantInvalide(f"valeur numérique attendue : {value!r}")
    try:
        # str() évite d'importer l'erreur binaire d'un flottant
        return Decimal(str(value))
    except (InvalidOperation, ValueError) as exc:
        raise MontantInvalide(f"valeur numérique attendue : {value!r}") from exc


def to_minor(value) -> int:
    """Euros HT -> centimes entiers. Refuse une fraction de centime."""
    cents = to_decimal(value) * 100
    if cents != cents.to_integral_value():
        raise MontantInvalide(f"montant avec fraction de centime : {value!r}")
    return int(cents)


def minor_to_decimal(minor: int) -> Decimal:
    return (Decimal(minor) / 100).quantize(Decimal("0.01"))


def format_eur(minor: int) -> str:
    """Format français : 2 400,00 €"""
    negatif = minor < 0
    entier, centimes = divmod(abs(minor), 100)
    groupes = f"{entier:,}".replace(",", " ")
    return f"{'-' if negatif else ''}{groupes},{centimes:02d} €"


def format_qty(value) -> str:
    d = to_decimal(value)
    if d == d.to_integral_value():
        return str(int(d))
    return str(d.normalize()).replace(".", ",")
