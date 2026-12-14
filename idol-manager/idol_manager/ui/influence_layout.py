"""Small power diagram for display only. No match RNG, rules or stored values."""
import math


def anchors(count,side):
    layouts={1:((.27,.50),),2:((.19,.29),(.35,.72)),
             3:((.17,.27),(.38,.49),(.20,.78)),
             4:((.15,.25),(.35,.34),(.14,.74),(.36,.79)),
             5:((.14,.25),(.33,.15),(.39,.52),(.13,.76),(.32,.85))}
    points=layouts.get(count,tuple((.14+.22*(i%2),.12+.76*i/max(1,count-1)) for i in range(count)))
    return points if side==0 else tuple((1-x,1-y) for x,y in points)


def clip(poly,a,b,limit):
    """Clip a convex polygon against a half plane in normalized stage space."""
    if not poly:return ()
    out=[];previous=poly[-1];dp=a*previous[0]+b*previous[1]-limit
    for point in poly:
        d=a*point[0]+b*point[1]-limit
        if (d<=0)!=(dp<=0):
            t=dp/(dp-d);out.append((previous[0]+t*(point[0]-previous[0]),previous[1]+t*(point[1]-previous[1])))
        if d<=0:out.append(point)
        previous=point;dp=d
    return tuple(out)


def cells(points,bias):
    result={}
    for identity,(x,y) in points.items():
        poly=((0.,0.),(1.,0.),(1.,1.),(0.,1.))
        for other,(ox,oy) in points.items():
            if identity==other:continue
            poly=clip(poly,2*(ox-x),2*(oy-y),ox*ox+oy*oy-x*x-y*y+bias.get(identity,0)-bias.get(other,0))
            if not poly:break
        result[identity]=poly
    return result


def area(poly):
    return abs(sum(x*poly[(i+1)%len(poly)][1]-y*poly[(i+1)%len(poly)][0] for i,(x,y) in enumerate(poly)))/2 if poly else 0.


def interior_center(poly,anchor):
    """Keep portraits inside their own shifting territory, including big leads."""
    if not poly:return anchor
    cross=[x*poly[(i+1)%len(poly)][1]-poly[(i+1)%len(poly)][0]*y for i,(x,y) in enumerate(poly)]
    signed=sum(cross)
    if abs(signed)<1e-10:return anchor
    centroid=tuple(sum((p[axis]+poly[(i+1)%len(poly)][axis])*cross[i] for i,p in enumerate(poly))/(3*signed) for axis in (0,1))
    inside=all((poly[(i+1)%len(poly)][0]-x)*(anchor[1]-y)-(poly[(i+1)%len(poly)][1]-y)*(anchor[0]-x)>=-1e-9 for i,(x,y) in enumerate(poly))
    return tuple(.75*a+.25*c for a,c in zip(anchor,centroid)) if inside else centroid


def target_shares(groups,counts,scores):
    """Amplify small differences visually, with a floor for every participant.

    These percentages are stage emphasis, never possession stats or scores.
    Relative power uses a log-softmax to avoid overflow on long saved replays.
    """
    if not any(groups):return {}
    a,b=scores
    balance=(a-b)/max(8,a+b)
    team_share=.5+.26*math.tanh(4.5*balance)
    out={}
    for side,ids in enumerate(groups):
        if not ids:continue
        raw=[4.4*math.log(max(0,counts.get(i,0))+2) for i in ids];largest=max(raw)
        weights=[math.exp(v-largest) for v in raw];total=sum(weights)
        for identity,w in zip(ids,weights):out[identity]=(.06/len(ids)+.94*w/total)*(team_share if side==0 else 1-team_share)
    total=sum(out.values())
    return {i:v/total for i,v in out.items()}


def fit_bias(points,targets,previous=None):
    """Bounded work on score changes; paint/tween never run this solver."""
    bias={i:(previous or {}).get(i,0.) for i in points}
    for _ in range(96):
        polygons=cells(points,bias)
        errors={i:targets[i]-area(polygons[i]) for i in points}
        if max((abs(v) for v in errors.values()),default=0)<.0002:break
        for i in points:bias[i]+=.20*errors[i]
        mean=sum(bias.values())/max(1,len(bias))
        bias={i:v-mean for i,v in bias.items()}
    return bias
