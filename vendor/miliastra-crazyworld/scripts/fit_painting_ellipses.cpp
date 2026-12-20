// C++17 worker for fit_painting_ellipses.py. Coordinates use image pixel centers.
#include <algorithm>
#include <array>
#include <cmath>
#include <cstdint>
#include <fstream>
#include <iomanip>
#include <iostream>
#include <limits>
#include <random>
#include <vector>

using RGB = std::array<int, 3>;
constexpr double pi = 3.141592653589793;
struct Ellipse {
    double x, y, a, b, angle;
    RGB color{};
    double gain = -1;
    int newPixels = 0;
};

struct Fit {
    int w, h;
    std::mt19937 rng;
    std::vector<RGB> target;
    std::vector<int> mask, valid, loss;
    std::vector<float> tangent;

    double random() { return std::generate_canonical<double, 32>(rng); }

    template<class Visitor> bool scan(const Ellipse &e, Visitor visit) const {
        double c = std::cos(e.angle*pi/180), s = std::sin(e.angle*pi/180);
        double invA = 1/(e.a*e.a), invB = 1/(e.b*e.b);
        double A = c*c*invA+s*s*invB, B = c*s*(invA-invB);
        double dyMax = std::hypot(e.a*s,e.b*c);
        int y0 = std::max(0,int(std::ceil(e.y-dyMax-.5)));
        int y1 = std::min(h-1,int(std::floor(e.y+dyMax-.5)));
        for (int y=y0; y<=y1; ++y) {
            double dy=y+.5-e.y, mid=e.x-.5-B*dy/A;
            double rad=std::sqrt(std::max(0.,A-invA*invB*dy*dy))/A;
            int first=std::max(0,int(std::ceil(mid-rad)));
            int last=std::min(w-1,int(std::floor(mid+rad)));
            for (int x=first; x<=last; ++x)
                if (!visit(y*w+x)) return false;
        }
        return true;
    }

    void score(Ellipse &e, const std::vector<int>* top=nullptr, int layer=-1,
               const std::vector<char>* painted=nullptr) const {
        e.gain=-std::numeric_limits<double>::infinity();
        e.newPixels=0;
        e.angle=std::fmod(std::round(e.angle)+360.,180.);
        e.a=std::max(.4,std::round(e.a*100)/100);
        e.b=std::max(.4,std::round(e.b*100)/100);
        double c=std::cos(e.angle*pi/180), s=std::sin(e.angle*pi/180);
        double dx=std::ceil(std::hypot(e.a*c,e.b*s)*100)/100;
        double dy=std::ceil(std::hypot(e.a*s,e.b*c)*100)/100;
        if (2*dx>w || 2*dy>h) return;
        e.x=std::clamp(std::round(e.x*100)/100,dx,w-dx);
        e.y=std::clamp(std::round(e.y*100)/100,dy,h-dy);
        double gain=0;
        std::array<double,3> sum{};
        int count=0;
        bool inside=scan(e,[&](int i){
            if (!mask[i]) return false;
            if (top && (*top)[i]>layer) return true;
            if (painted && !(*painted)[i]) ++e.newPixels;
            ++count;
            gain+=loss[i];
            for(int k=0;k<3;++k){
                int v=target[i][k];
                sum[k]+=v;
                gain-=v*v;
            }
            return true;
        });
        if (!inside || !count) return;
        for(int k=0;k<3;++k){
            int v=int(std::round(sum[k]/count));
            e.color[k]=v;
            gain+=2*v*sum[k]-double(count)*v*v;
        }
        e.gain=gain;
    }

    Ellipse next(int step,int budget,int candidates) {
        Ellipse best{};
        auto consider=[&](Ellipse e){score(e); if(e.gain>best.gain) best=e;};
        double radius=std::max(2.,std::sqrt(double(valid.size())/(step+3)));
        for(int j=0;j<candidates;++j){
            int id=valid[rng()%valid.size()];
            for(int k=0;k<8;++k){
                int trial=valid[rng()%valid.size()];
                if(loss[trial]*(.65+random()*.7)>loss[id]) id=trial;
            }
            double a=.6+radius*(.12+1.4*random());
            double angle=random()<.8?tangent[id]+(random()-.5)*24:random()*180;
            double ratio=(step<budget/6?.25:.1)+random()*.65;
            consider({id%w+.5,id/w+.5,a,a*ratio,angle});
            if (j%8==0) consider({id%w+.5,id/w+.5,.45,.45,0});
        }
        for(int j=0;j<candidates/3 && best.gain>0;++j){
            Ellipse e=best;
            e.x+=(random()-.5)*e.a*.65;
            e.y+=(random()-.5)*e.a*.65;
            e.a*=std::exp((random()-.5)*.85);
            e.b*=std::exp((random()-.5)*.85);
            e.angle+=(random()-.5)*32;
            consider(e);
        }
        return best;
    }

    void paint(const Ellipse &e, std::vector<char>* painted=nullptr) {
        scan(e,[&](int id){
            if(painted) (*painted)[id]=1;
            loss[id]=0;
            for(int k=0;k<3;++k){
                int d=target[id][k]-e.color[k];
                loss[id]+=d*d;
            }
            return true;
        });
    }

    void refine(std::vector<Ellipse>& ellipses, int passes) {
        for(int pass=0;pass<passes;++pass){
            std::vector<int> top(w*h,-1);
            for(int i=0;i<int(ellipses.size());++i)
                scan(ellipses[i],[&](int id){top[id]=i; return true;});
            std::fill(loss.begin(),loss.end(),50000);
            std::vector<char> painted(w*h,0);
            for(int i=0;i<int(ellipses.size());++i){
                Ellipse best=ellipses[i];
                score(best,&top,i,&painted);
                int required=best.newPixels;
                for(int attempt=0;attempt<38;++attempt){
                    Ellipse trial=best;
                    double scale=.40/(1.+.45*pass)*(attempt<22?1.:.45);
                    trial.x+=(random()-.5)*scale*best.a;
                    trial.y+=(random()-.5)*scale*best.b;
                    trial.a*=std::exp((random()-.5)*scale);
                    trial.b*=std::exp((random()-.5)*scale);
                    trial.angle+=(random()-.5)*scale*180/pi;
                    score(trial,&top,i,&painted);
                    // Only newly covered pixels visible above earlier paint contribute to coverage.
                    if(trial.newPixels>=required && trial.gain>best.gain) best=trial;
                }
                ellipses[i]=best;
                paint(best,&painted);
            }
        }
    }
};

int main(int argc,char** argv) {
    if(argc!=7) return 1;
    std::ifstream in(argv[1],std::ios::binary);
    std::ofstream out(argv[2]);
    int32_t dims[2]{};
    in.read(reinterpret_cast<char*>(dims),sizeof(dims));
    Fit f{dims[0],dims[1],std::mt19937(static_cast<unsigned>(std::stoul(argv[5])))};
    int n=f.w*f.h;
    f.target.resize(n); f.mask.resize(n); f.tangent.resize(n); f.loss.assign(n,50000);
    for(auto &p:f.target) for(auto &v:p) v=in.get();
    for(int i=0;i<n;++i) if((f.mask[i]=in.get())!=0) f.valid.push_back(i);
    in.read(reinterpret_cast<char*>(f.tangent.data()),n*sizeof(float));
    if(!in || !out || f.valid.empty()) return 2;
    int budget=std::stoi(argv[3]), candidates=std::stoi(argv[4]);
    out<<std::fixed<<std::setprecision(2);
    std::vector<Ellipse> ellipses;
    for(int i=0;i<budget;++i){
        auto e=f.next(i,budget,candidates);
        if(e.gain<=0){
            auto peak=std::max_element(f.valid.begin(),f.valid.end(),
                [&](int a,int b){return f.loss[a]<f.loss[b];});
            if(f.loss[*peak]==0) break;
            e={*peak%f.w+.5,*peak/f.w+.5,.45,.45,0};
            f.score(e);
        }
        f.paint(e);
        ellipses.push_back(e);
    }
    f.refine(ellipses,std::stoi(argv[6]));
    for(const auto& e:ellipses){
        out<<e.x<<' '<<e.y<<' '<<e.a<<' '<<e.b<<' '<<e.angle;
        for(int v:e.color) out<<' '<<v;
        out<<'\n';
    }
    return out?0:3;
}
