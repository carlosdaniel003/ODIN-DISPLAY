"""Semantic patterns for the calibrated display, independent of CNN and geometry registration."""
from .segment_geometry import SEGMENTS

NAMES=tuple(s.name for s in SEGMENTS)
DIGITS=tuple(tuple(int(letter in lit) for letter in "ABCDEFG")
             for lit in ("ABCDEF","BC","ABDEG","ABCDG","BCFG",
                         "ACDFG","ACDEFG","ABC","ABCDEFG","ABCDFG"))
BLANK=(0,)*7


def pattern(glyphs,fm=0,point=0):
    return tuple(int(letter in lit) for lit in glyphs for letter in "ABCDEFG")+(fm,point)


# Recorded patterns of all 17 illuminated OK crops in the frozen V3 report.
FIXED={
    "HI":(pattern(("","BCEFG","BC","")),),
    "BT":(pattern(("CDEFG","DEF","BCDEF","ADEFG")),
          # Operator-confirmed combined B/C/G variation; only valid with the
          # rest of BLUE intact and the BT expert independently agreeing.
          pattern(("CDEFG","BCDEFG","BCDEF","ADEFG"))),
    "USB":(pattern(("","BCDEF","ACDFG","CDEFG")),),
    "AUX":(pattern(("","ABCEFG","BCDEF","BCEFG")),),
}
HI_EXPECTED=FIXED["HI"][0]
FM_EXPECTED=pattern(("","ABC","ACDEFG","ABCDEF"),1,1)


def mismatch(observed,expected):
    return sum(a is not None and b is not None and a!=b for a,b in zip(observed,expected))


def consensus(patterns):
    return tuple(col[0] if all(v==col[0] for v in col) else None for col in zip(*patterns))


def nearest(observed,patterns):
    distance=min(mismatch(observed,p) for p in patterns)
    return distance,consensus([p for p in patterns if mismatch(observed,p)==distance])


def expected_for(check,observed):
    """Nearest legal semantic patterns, not a photometric or learned state reader.

    FM allows a blank or leading 1 and three decimal digits, with FM and
    PONTO lit. No particular frequency is required. Uncertain leading states
    still block approval (1B ON lacks support in the current checkpoint).
    """
    if check!="FM":
        return nearest(observed,FIXED[check])
    groups=( (BLANK,DIGITS[1]), DIGITS,DIGITS,DIGITS )
    distance=0
    result=[]
    for i,options in enumerate(groups):
        d,expected=nearest(observed[7*i:7*i+7],options)
        distance+=d
        result.extend(expected)
    distance+=mismatch(observed[28:],(1,1))
    return distance,tuple(result)+(1,1)
