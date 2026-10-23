import csv, statistics as st, random
from scipy.stats import spearmanr, mannwhitneyu, kruskal
hi = "법률 사무원|기자 및 언론 전문가|정부행정 전문가 및 관련 종사자|텔레마케터|회계·세무·감정 전문가|광고·조사·상품기획·행사기획 전문가|데이터 전문가|금융·보험 전문가|경영지원 사무원|인문·사회과학 연구원|소프트웨어 개발자|자연과학 연구원 및 시험원|정부행정 사무원|무역·운송·생산·품질 사무원|정보시스템 및 웹 운영자|컴퓨터시스템 전문가|회계·경리 사무원".split("|")
mid = "생명과학 연구원 및 시험원|경영·인사 전문가|사회복지사 및 상담사|행정·경영·금융·보험 관리자|기술·해외 영업원 및 상품중개인|컴퓨터하드웨어·통신공학 기술자|금융·보험 사무원|작가·통번역가|문화·예술 기획자 및 매니저|전문서비스 관리자|네트워크 시스템 개발자 및 정보보안 전문가|문리·기술·예능 강사|디자이너|금융·보험 영업원|여행 서비스원|건축·토목공학 기술자 및 시험원|안내·고객상담·통계·비서 및 기타 사무원|전기·전자공학 기술자 및 시험원|영업·판매·운송 관리자|자동차 및 제품 영업원|학예사·사서·기록물관리사|미용·여행·숙박·음식·경비·청소 관리자".split("|")
low = "법률 전문가|의회의원·고위공무원 및 기업 고위임원|부동산 컨설턴트 및 중개사|대학 교수 및 강사|약사 및 한약사|화학공학 기술자 및 시험원|판매 종사자".split("|")
assert len(hi)==17 and len(mid)==22 and len(low)==7
rows = list(csv.DictReader(open('data/baseline_all.csv', encoding='utf-8-sig')))
names = {r['jobCls'] for r in rows}
for g in hi+mid+low:
    if g not in names: print("미매칭:", g)
def grp(c): return 3 if c in hi else 2 if c in mid else 1 if c in low else 0
lab = {3:'고노출',2:'중노출',1:'저노출',0:'비노출'}
data = [(grp(r['jobCls']), float(r['baseline']), r['jobCls']) for r in rows]
for g in (3,2,1,0):
    v=[b for gg,b,_ in data if gg==g]
    print(f"{lab[g]}: 직업 {len(v)}개, 소분류 {len({c for gg,b,c in data if gg==g})}개, 기준선 평균 {st.mean(v):.2f}, 중앙값 {st.median(v):.2f}")
g=[d[0] for d in data]; b=[d[1] for d in data]
print("직업 단위 Spearman(노출군 순서 vs 기준선):", spearmanr(g,b))
print("Kruskal:", kruskal(*[[bb for gg,bb,_ in data if gg==k] for k in (0,1,2,3)]))
hv=[bb for gg,bb,_ in data if gg==3]; nv=[bb for gg,bb,_ in data if gg==0]
u=mannwhitneyu(hv,nv); print("AUC 고노출 vs 비노출:", u.statistic/(len(hv)*len(nv)), u.pvalue)
hm=[bb for gg,bb,_ in data if gg>=2]; u=mannwhitneyu(hm,nv); print("AUC 중·고 vs 비노출:", u.statistic/(len(hm)*len(nv)))
# 소분류 단위
import collections
agg=collections.defaultdict(list)
for gg,bb,c in data: agg[c].append(bb)
cg=[grp(c) for c in agg]; cb=[st.mean(v) for v in agg.values()]
print("소분류 단위 n=",len(agg), spearmanr(cg,cb))
# 저노출 이상치
print("저노출 소분류 평균:", sorted([(round(st.mean(agg[c]),2),c) for c in low if c in agg]))
# 비노출 중 기준선 높은 소분류
print("비노출 상위:", sorted([(round(st.mean(v),2),c) for c,v in agg.items() if grp(c)==0], reverse=True)[:8])
print("고노출 하위:", sorted([(round(st.mean(v),2),c) for c,v in agg.items() if grp(c)==3])[:5])
