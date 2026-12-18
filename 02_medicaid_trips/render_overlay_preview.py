import os,json,math
import matplotlib
matplotlib.use("Agg")
import matplotlib.pyplot as plt
from matplotlib.patches import Polygon
from matplotlib.lines import Line2D
from matplotlib.colors import Normalize
from matplotlib.cm import ScalarMappable

out=os.path.join(os.getcwd(),"outputs","ctap-mas-aug-2026")
def load(name):
    return json.load(open(os.path.join(out,name),encoding="utf-8"))["features"]
zcta=load("zip_trip_volume_polygons.geojson")
sites=load("nyc_aging_oac_sites.geojson")
facility_zip=load("trip_facility_zip_counts.geojson")
disability=load("disability_bronx.geojson")

vmax=max([f["properties"].get("TotalEndpoints",0) for f in zcta] or [1])
norm=Normalize(vmin=0,vmax=vmax)
cmap=plt.get_cmap("YlGnBu")
panels=[
    ("Brooklyn",(-74.05,-73.83,40.56,40.75),False),
    ("Queens",(-73.96,-73.70,40.54,40.82),False),
    ("Bronx",(-73.95,-73.75,40.79,40.92),True),
]

fig,axes=plt.subplots(1,3,figsize=(16,8),dpi=220)
fig.patch.set_facecolor("white")
for ax,(borough,bounds,has_disability) in zip(axes,panels):
    xmin,xmax,ymin,ymax=bounds
    ax.set_facecolor("#F4F6F8")
    if has_disability:
        dvals=[f["properties"].get("PopWithDis") or 0 for f in disability]
        dmax=max(dvals or [1])
        dnorm=Normalize(vmin=0,vmax=dmax)
        for f in disability:
            geom=f.get("geometry") or {}; coords=geom.get("coordinates",[])
            polys=coords if geom.get("type")=="MultiPolygon" else [coords] if geom.get("type")=="Polygon" else []
            val=f["properties"].get("PopWithDis") or 0
            for poly in polys:
                if not poly: continue
                ring=poly[0]
                ax.add_patch(Polygon(ring,closed=True,facecolor=plt.get_cmap("OrRd")(dnorm(val)),edgecolor="#5A5A5A",linewidth=.25,alpha=.45,zorder=1))
    for f in zcta:
        geom=f.get("geometry") or {}; coords=geom.get("coordinates",[])
        polys=coords if geom.get("type")=="MultiPolygon" else [coords] if geom.get("type")=="Polygon" else []
        val=f["properties"].get("TotalEndpoints") or 0
        if not val: continue
        color=cmap(norm(val))
        for poly in polys:
            if not poly: continue
            ring=poly[0]
            ax.add_patch(Polygon(ring,closed=True,facecolor=color,edgecolor="#58707C",linewidth=.22,alpha=.72,zorder=2))
    # ZIP-level facility destination totals use interior points, not individual medical site addresses.
    fx=[]; fy=[]; fs=[]
    for f in facility_zip:
        x,y=f["geometry"]["coordinates"]
        if xmin<=x<=xmax and ymin<=y<=ymax:
            fx.append(x); fy.append(y); fs.append(8+4*math.sqrt(f["properties"].get("Distinct_Facility_Count") or 0))
    if fx: ax.scatter(fx,fy,s=fs,marker="^",color="#D86643",edgecolor="white",linewidth=.35,alpha=.86,zorder=4)
    sx=[]; sy=[]
    for f in sites:
        x,y=f["geometry"]["coordinates"]
        if xmin<=x<=xmax and ymin<=y<=ymax: sx.append(x); sy.append(y)
    if sx: ax.scatter(sx,sy,s=12,marker="o",color="#183D67",edgecolor="white",linewidth=.4,alpha=.92,zorder=5)
    ax.set_xlim(xmin,xmax); ax.set_ylim(ymin,ymax); ax.set_aspect("equal",adjustable="box")
    ax.set_title(borough,fontsize=13,fontweight="bold",color="#17365D",pad=8)
    ax.tick_params(axis="both",labelsize=7,colors="#555555")
    ax.set_xlabel("Longitude",fontsize=8); ax.set_ylabel("Latitude",fontsize=8)
    ax.grid(color="white",linewidth=.6,zorder=0)
    if has_disability:
        ax.text(.02,.02,"Existing disability layer: tract population",transform=ax.transAxes,fontsize=7,color="#4B352B",ha="left",va="bottom",bbox=dict(facecolor="white",alpha=.8,edgecolor="none",pad=2))
    else:
        ax.text(.02,.02,"Disability tract layer not present in source project",transform=ax.transAxes,fontsize=7,color="#555555",ha="left",va="bottom",bbox=dict(facecolor="white",alpha=.8,edgecolor="none",pad=2))

fig.suptitle("August 2026 wheelchair trip demand and NYC Aging sites",fontsize=16,fontweight="bold",color="#17365D",y=.96)
fig.text(.5,.915,"Trip records by 2020 ZIP Code Tabulation Area; public Older Adult Center sites shown as point markers",ha="center",fontsize=10,color="#4F5B66")
sm=ScalarMappable(norm=norm,cmap=cmap); sm.set_array([])
cbar=fig.colorbar(sm,ax=axes,orientation="horizontal",fraction=.045,pad=.08,aspect=50)
cbar.set_label("Pickup + drop-off trip records across providers",fontsize=9)
handles=[
    Line2D([0],[0],marker="o",color="none",markerfacecolor="#183D67",markeredgecolor="white",markersize=7,label="NYC Aging-funded Older Adult Center site"),
    Line2D([0],[0],marker="^",color="none",markerfacecolor="#D86643",markeredgecolor="white",markersize=7,label="MAS facility destinations summarized by ZIP interior point")
]
fig.legend(handles=handles,loc="lower center",bbox_to_anchor=(.5,.025),ncol=2,frameon=False,fontsize=9)
fig.text(.5,.002,"ZIP polygons approximate postal areas. Bronx tracts come from the supplied ArcGIS map; that project’s disability layer does not include Brooklyn or Queens. No member IDs or exact trip addresses are shown.",ha="center",fontsize=8,color="#555555")
fig.subplots_adjust(left=.04,right=.98,top=.88,bottom=.20,wspace=.14)
path=os.path.join(out,"trip_facility_disability_overlay_preview.png")
fig.savefig(path,facecolor="white",bbox_inches="tight")
print(path)