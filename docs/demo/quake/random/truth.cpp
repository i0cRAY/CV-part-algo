// 標準答案：3D 模型由上往下看的高度（2.5 cm 一點），直接套 spec §6.2 的門檻，不做 0.25 m 格子平均。
// 展示用的測試工具，不在 CMake 裡，也不是開發板程式的一部分。
// 用法：truth <三角形.f32> <全區隨機點數> <有起伏處隨機點數>   亂數種子固定，同樣的參數每次輸出相同
//       truth <三角形.f32> <x1> <y1> <x2> <y2> ...              只算指定的地點
// 輸出每行：組別 x y 地面高 標準答案 坡度 粗糙度 最高凸起 最深低處 低處最大正方形邊長 凸起像素數（長度單位 m）
// 標準答案：ok 可投；其餘不可投：slope 太斜、rough 不夠平、high 有凸起物、hole:low 有坑或屋頂邊、hole:base 找不到基準面
#include <algorithm>
#include <cmath>
#include <cstdio>
#include <cstdlib>
#include <random>
#include <string>
#include <vector>
using namespace std;
struct T{float v[9];};
vector<T> tri; vector<vector<int>> bin; constexpr int BW=400,BH=400; constexpr double X0=-260,Y0=-110,P=0.025;
constexpr int N=108; constexpr int M=4; // N 格 = 2.7 m；外圈範圍 = 中間 100 格
double H[N][N];
void raster(double cx,double cy){
  double x0=cx-N*P/2,y0=cy-N*P/2; for(auto&r:H)for(double&h:r)h=-0.5; // 模型外是 z=-0.5 的地平面
  vector<int> c; for(int j=int(y0-Y0);j<=int(y0+N*P-Y0);++j)for(int i=int(x0-X0);i<=int(x0+N*P-X0);++i)if(i>=0&&j>=0&&i<BW&&j<BH)c.insert(c.end(),bin[j*BW+i].begin(),bin[j*BW+i].end());
  sort(c.begin(),c.end()); c.erase(unique(c.begin(),c.end()),c.end());
  for(int k:c){auto&v=tri[k].v; double d=(v[3]-v[0])*(v[7]-v[1])-(v[6]-v[0])*(v[4]-v[1]); if(fabs(d)<1e-12)continue;
    auto mm=[&](int a){return minmax({v[a],v[a+3],v[a+6]});}; auto [ax,bx]=mm(0); auto [ay,by]=mm(1);
    for(int j=max(0,int(floor((ay-y0)/P-.5)));j<=min(N-1,int(ceil((by-y0)/P)));++j)for(int i=max(0,int(floor((ax-x0)/P-.5)));i<=min(N-1,int(ceil((bx-x0)/P)));++i){
      double x=x0+(i+.5)*P,y=y0+(j+.5)*P,a=((x-v[0])*(v[7]-v[1])-(v[6]-v[0])*(y-v[1]))/d,b=((v[3]-v[0])*(y-v[1])-(x-v[0])*(v[4]-v[1]))/d;
      if(a>=-1e-6&&b>=-1e-6&&a+b<=1+1e-6)H[j][i]=max(H[j][i],v[2]+a*(v[5]-v[2])+b*(v[8]-v[2]));}}}
struct R{string why; double med,slope,rms,hi,lo,sq,range; int thin;};
R eval(){ R r{}; vector<double> z; int a=N/2-20,b=N/2+20;
  for(int j=a;j<b;++j)for(int i=a;i<b;++i)z.push_back(H[j][i]);
  nth_element(z.begin(),z.begin()+800,z.end()); r.med=z[800]; double mn=1e9,mx=-1e9;
  for(int j=M;j<N-M;++j)for(int i=M;i<N-M;++i){mn=min(mn,H[j][i]);mx=max(mx,H[j][i]);}
  r.range=mx-mn;
  double A=0,Bb=0,C=r.med; int n=0; bool ok=true;
  for(int it=0;it<3&&ok;++it){ double s[9]={}; n=0; // 內點：第一輪對中位數，之後對平面
    for(int j=a;j<b;++j)for(int i=a;i<b;++i){double x=(i-N/2+.5)*P,y=(j-N/2+.5)*P,h=H[j][i]; if(fabs(h-r.med)>=.4||(it&&fabs(h-(A*x+Bb*y+C))>=.4))continue;
      ++n;s[0]+=x*x;s[1]+=x*y;s[2]+=x;s[3]+=y*y;s[4]+=y;s[5]+=x*h;s[6]+=y*h;s[7]+=h;}
    if(n<800){ok=false;break;}
    double m[3][4]={{s[0],s[1],s[2],s[5]},{s[1],s[3],s[4],s[6]},{s[2],s[4],double(n),s[7]}};
    for(int p=0;p<3;++p)for(int q=0;q<3;++q)if(q!=p){double f=m[q][p]/m[p][p];for(int k=0;k<4;++k)m[q][k]-=f*m[p][k];}
    A=m[0][3]/m[0][0];Bb=m[1][3]/m[1][1];C=m[2][3]/m[2][2]; }
  if(!ok){r.why="hole:base";return r;}
  r.slope=atan(hypot(A,Bb))*180/M_PI; double e=0; r.hi=r.lo=0; vector<vector<int>> S(N,vector<int>(N)); bool edge=false; int k=0;
  for(int j=M;j<N-M;++j)for(int i=M;i<N-M;++i){double q=H[j][i]-(A*(i-N/2+.5)*P+Bb*(j-N/2+.5)*P+C); if(j>=a&&j<b&&i>=a&&i<b&&fabs(q)<.4)e+=q*q;
    r.hi=max(r.hi,q);r.lo=max(r.lo,-q); r.thin+=q>=.4; if(q<=-.4){S[j][i]=1+min({S[j-1][i],S[j][i-1],S[j-1][i-1]});k=max(k,S[j][i]); if(j==M||i==M||j==N-M-1||i==N-M-1)edge=true;}}
  r.rms=sqrt(e/n); r.sq=k*P; r.why=r.slope>10?"slope":r.rms>.1?"rough":(r.sq>=.4||edge)?"hole:low":r.hi>=.4?"high":"ok"; return r;}
int main(int c,char**v){ FILE*f=c>1?fopen(v[1],"rb"):nullptr; if(!f){fprintf(stderr,"讀不到三角形檔\n");return 1;} T t; bin.resize(BW*BH); while(fread(&t,36,1,f)==1){int k=int(tri.size());tri.push_back(t);
   auto lo=[&](int a){return min({t.v[a],t.v[a+3],t.v[a+6]});};auto hi=[&](int a){return max({t.v[a],t.v[a+3],t.v[a+6]});};
   for(int j=max(0,int(lo(1)-Y0));j<=min(BH-1,int(hi(1)-Y0));++j)for(int i=max(0,int(lo(0)-X0));i<=min(BW-1,int(hi(0)-X0));++i)bin[j*BW+i].push_back(k);}
  auto out=[&](const char*g,double x,double y,const R&r){printf("%s %.2f %.2f %.3f %s %.2f %.3f %.3f %.3f %.3f %d\n",g,x,y,r.med,r.why.c_str(),r.slope,r.rms,r.hi,r.lo,r.sq,r.thin);};
  if(c>4){for(int i=2;i+1<c;i+=2){double x=atof(v[i]),y=atof(v[i+1]);raster(x,y);out("P",x,y,eval());}return 0;}
  if(c!=4){fprintf(stderr,"參數不對，用法見檔案開頭\n");return 2;} int na=atoi(v[2]),nb=atoi(v[3]); mt19937 g(20261223); uniform_real_distribution<double> ux(-232,74),uy(-86,230); long tried=0,blocked=0;
  while(na>0||nb>0){double x=round(ux(g)*100)/100,y=round(uy(g)*100)/100; if(fabs(x)<3&&fabs(y)<3)continue; raster(x,y);R r=eval();++tried;
    double mx=-1;for(auto&q:H)for(double h:q)mx=max(mx,h); if(mx-r.med>4.2||r.med<-.4){++blocked;continue;} // 4.5 m 的相機下降不到這裡／模型外
    if(na>0){--na;out("A",x,y,r);} else if(r.range>.1){--nb;out("B",x,y,r);}}
  fprintf(stderr,"tris %zu tried %ld blocked %ld\n",tri.size(),tried,blocked);}
