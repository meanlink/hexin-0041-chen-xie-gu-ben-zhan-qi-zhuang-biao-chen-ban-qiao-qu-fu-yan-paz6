"""Exact independent corner Gaussian processes sharing a covariance matrix."""
from dataclasses import dataclass
from math import sqrt

import numpy as np

from core.errors import DomainError
from domain.conditioning import CORNERS

NOISE_MM = 0.04
UPPER_Z = 1.645


@dataclass(frozen=True)
class CornerFit:
    means: list[float]
    sigma_mm: float

    def bounds(self):
        return [mean + UPPER_Z * self.sigma_mm for mean in self.means]


def scaled(humidity, dwell):
    return np.array([float(humidity) / 12, np.log1p(float(dwell)) / 0.7])


def infer(notes, target):
    levels = [note["humidity_pct"] for note in notes]
    dwell = [note["dwell_hours"] for note in notes]
    if len(notes) < 6 or len(set(levels)) < 3 or len(set(dwell)) < 2:
        raise DomainError(409, "Fit requires at least six readings across three humidities and two dwell times")
    if not min(levels) <= target.humidity_pct <= max(levels) or not min(dwell) <= target.dwell_hours <= max(dwell):
        raise DomainError(409, "Requested climate lies outside the tested conditioning envelope")
    coordinates = np.stack([scaled(humidity, hours) for humidity, hours in zip(levels, dwell)])
    sample = scaled(target.humidity_pct, target.dwell_hours)
    delta = coordinates[:, None] - coordinates[None, :]
    kernel = np.exp(-0.5 * (delta**2).sum(axis=-1))
    cross_covariance = np.exp(-0.5 * ((coordinates - sample)**2).sum(axis=1))
    outcomes = np.asarray([[float(note[field]) for field in CORNERS.values()] for note in notes])
    center = outcomes.mean(axis=0)
    root = np.linalg.cholesky(kernel + NOISE_MM**2 * np.eye(len(notes)))
    projected = np.linalg.solve(root, cross_covariance)
    mean = center + projected @ np.linalg.solve(root, outcomes - center)
    sigma = sqrt(max(1e-9, 1 - projected @ projected))
    return CornerFit(np.maximum(mean, 0).tolist(), sigma)
