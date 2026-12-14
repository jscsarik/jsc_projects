"""Independent, seeded female-name generator; no DB, photo or game imports."""
from dataclasses import dataclass
from bisect import bisect_right
from itertools import accumulate
from functools import lru_cache
import random

from .korean_name_data import (
    SURNAME_WEIGHTS, FEMALE_GIVEN_NAMES, BLOCKED_FRAGMENTS, NAME_DATA_VERSION,
)


def acceptable_name(surname: str, given_name: str) -> bool:
    full = surname + given_name
    return (
        len(surname) in (1, 2) and len(given_name) == 2
        and all('\uac00' <= char <= '\ud7a3' for char in full)
        and all(a != b for a, b in zip(full, full[1:]))
        and not any(word in full for word in BLOCKED_FRAGMENTS)
    )


@dataclass(frozen=True)
class KoreanName:
    surname: str
    given_name: str
    version: str = NAME_DATA_VERSION

    @property
    def full_name(self):
        return self.surname + self.given_name


@lru_cache(maxsize=16)
def _allowed_names(surnames,given_names):
    # Immutable validation is independent of RNG/seed. Each generator still
    # owns its original private RNG and a separate allowed-name mapping.
    return tuple((surname,tuple(name for name in given_names if acceptable_name(surname,name))) for surname in surnames)


class FemaleNameGenerator:
    """Surname first; filter given names without rerolling surname frequency.

    Duplicate full names are intentional. A person's ID must never derive from
    the result. This local RNG cannot consume the game's ability/contract RNG.
    """
    def __init__(self, seed=None, *, surnames=SURNAME_WEIGHTS, given_names=FEMALE_GIVEN_NAMES):
        self.rng = random.Random(seed)
        self.surnames = tuple(surnames)
        if (not self.surnames or len({s for s, _ in self.surnames}) != len(self.surnames)
                or any(type(w) is not int or w <= 0 for _, w in self.surnames)):
            raise ValueError('성씨와 양의 정수 가중치가 필요합니다.')
        self.cumulative = tuple(accumulate(w for _, w in self.surnames))
        given_names = tuple(dict.fromkeys(given_names))
        self.allowed = dict(_allowed_names(tuple(s for s,_ in self.surnames),given_names))
        if not all(self.allowed.values()):
            raise ValueError('모든 성씨에 사용할 수 있는 여성 이름이 필요합니다.')

    def generate(self) -> KoreanName:
        i = bisect_right(self.cumulative, self.rng.randrange(self.cumulative[-1]))
        surname = self.surnames[i][0]
        return KoreanName(surname, self.rng.choice(self.allowed[surname]))

    def generate_many(self, count: int) -> tuple[KoreanName, ...]:
        if type(count) is not int or count < 0:
            raise ValueError('인원은 0 이상의 정수여야 합니다.')
        return tuple(self.generate() for _ in range(count))

    def generate_unique(self, used: set[str]) -> KoreanName:
        for _ in range(64):
            name=self.generate()
            if name.full_name not in used:return name
        # Exhaustive fallback avoids both an infinite retry and needless
        # duplicates when rare-surname names remain available.
        for surname,_ in self.surnames:
            for given in self.allowed[surname]:
                if surname+given not in used:return KoreanName(surname,given)
        return self.generate()  # Finite dictionary exhausted: keep game moving.
