// Shared terrain interpolation and compartment checks.
export function inside(p,poly){let hit=false;for(let i=0,j=poly.length-1;i<poly.length;j=i++){const a=poly[i],b=poly[j];if((a[1]>p[1])!==(b[1]>p[1])&&p[0]<(b[0]-a[0])*(p[1]-a[1])/(b[1]-a[1])+a[0])hit=!hit}return hit}
export function floorAt(nav,x,y){
 const gx=(x-nav.origin[0])/nav.resolution-.5,gy=(y-nav.origin[1])/nav.resolution-.5,ix=Math.floor(gx),iy=Math.floor(gy),tx=gx-ix,ty=gy-iy;
 const at=(a,b)=>nav.floor[Math.max(0,Math.min(nav.height-1,b))*nav.width+Math.max(0,Math.min(nav.width-1,a))];
 return (at(ix,iy)*(1-tx)+at(ix+1,iy)*tx)*(1-ty)+(at(ix,iy+1)*(1-tx)+at(ix+1,iy+1)*tx)*ty;
}
export function clearance(nav,name){return name==='uav'?Math.min(nav.site?.uav_clearance_m??1.1,nav.site?.uav_max_agl_m??1.5):nav.site?.ugv_clearance_m??.13}
export function snapStart(nav,p,name){
 const mask=name==='uav'?nav.air:nav.ground,zone=nav.site?+inside([p.x,p.y],nav.site.partition_wall):null;let best=-1,d=Infinity;
 for(let i=0;i<mask.length;i++){if(!mask[i]||(zone!==null&&nav.regions[i]!==zone))continue;const x=nav.origin[0]+(i%nav.width+.5)*nav.resolution,y=nav.origin[1]+(Math.floor(i/nav.width)+.5)*nav.resolution,delta=Math.hypot(x-p.x,y-p.y);if(delta<d){d=delta;best=i}}
 if(best<0)throw Error('No reachable start cell');
 const x=nav.origin[0]+(best%nav.width+.5)*nav.resolution,y=nav.origin[1]+(Math.floor(best/nav.width)+.5)*nav.resolution;
 return {x,y,z:floorAt(nav,x,y)};
}
