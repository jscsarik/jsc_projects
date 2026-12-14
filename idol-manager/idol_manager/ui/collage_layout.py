"""Small deterministic, contribution-weighted stage partitions. No game rules."""
from dataclasses import dataclass

@dataclass(frozen=True)
class Cell:
    x:float
    y:float
    width:float
    height:float
    @property
    def area(self):return self.width*self.height

def shares(successes):
    """A 55% equal reserve keeps every participant visible at any score."""
    if not successes:return ()
    raw=[(max(0,s)+3)**.85 for s in successes]
    total=sum(raw);n=len(raw)
    return tuple(.55/n+.45*r/total for r in raw)

def team_fraction(a,b):
    """Keep both teams present; only saved display totals affect their width."""
    return .5+.14*(a-b)/max(8,a+b)

def partition(people,contributions,team_scores):
    """Portrait-friendly staggered columns; topology never changes during play.

    Five members form a 2 / 1 / 2 arrangement, three form 1 / 2. Cells are
    weighted inside each group and preserve the participant order.
    """
    result={};weights={};boundary=team_fraction(*team_scores)
    for team,ids in enumerate(people):
        if not ids:continue
        x,width=(0.,boundary) if team==0 else (boundary,1-boundary)
        local=shares([contributions.get(p,0) for p in ids])
        weights.update(zip(ids,local))
        n=len(ids)
        groups=((0,),) if n==1 else ((0,),(1,)) if n==2 else ((0,),(1,2)) if n==3 else ((0,1),(2,3)) if n==4 else ((0,1),(2,),(3,4)) if n==5 else tuple((i,) for i in range(n))
        left=x
        for group in groups:
            group_weight=sum(local[i] for i in group)
            col_width=width*group_weight
            top=0.
            for i in group:
                height=local[i]/group_weight
                result[ids[i]]=Cell(left,top,col_width,height)
                top+=height
            left+=col_width
    return result,weights,boundary

def meaningful(previous,current,threshold=.0035):
    if previous.keys()!=current.keys():return True
    return any(abs(current[p].area-previous[p].area)>=threshold or
               abs(current[p].x-previous[p].x)>=.006 for p in current)
