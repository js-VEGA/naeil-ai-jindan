// 진단 방법과 검증 결과(#/method). 2차 평가는 사이트만 보므로 기획안의 약속과 측정값을 여기서 대조해 보여 준다.
// 숫자는 실행해서 나온 값만 적는다(eval/*.md, data/run_meta.json). 목표 미달·측정 전도 그대로 적는다. 값이 바뀌면 여기도 고친다.
const AS_OF = '2026년 10월 30일'
const PAPER = 'https://arxiv.org/abs/2303.10130'

const STATE = {
  ok: ['달성', 'major'],
  no: ['미달', 'rev'],
  wait: ['측정 전', 'line'],
  skip: ['진행하지 못함', 'line'],
}

const CHECKS = [
  ['사람 판정과의 일치', '새 표본 100과업, 노출 여부 κ 0.6 이상', 'κ 0.51, 일치율 78%', 'no', 'AI와 사람이 같은 답을 낸 정도. κ는 우연히 맞을 몫을 뺀 값으로 1이면 완전 일치예요.'],
  ['반복 안정성', '3회 모두 같은 과업 80% 이상', '94.0% (전체 3,689과업, 노출 여부)', 'ok', '같은 과업을 3번 판정했을 때 답이 모두 같은 비율.'],
  ['공식 기준선 전수 비교', '461개 직업 Spearman ρ\u00a00.4\u00a0이상', 'ρ 0.67 (95% 신뢰구간 0.61~0.71)', 'ok', 'AI 판정과 고용24 공식 점수가 매긴 직업 순서가 닮은 정도. ρ는 1이면 순서가 같아요.'],
  ['NCS 매칭 적합도', '상위 1개 적합 60%, 상위 3개 중 적합 90% 이상', 'AI 상위 1개 80%, 상위 3개 중 92% (키워드 58%, 82%)', 'ok', 'AI가 과업에 붙인 능력단위가 맞는지 사람이 본 비율.'],
  ['재직자 사용자 테스트', '완료율 80%, 소요 시간 중앙값 5분 이내, 다음 할 일이 분명해졌다 80%', '재직자 참여자를 모으지 못해 진행하지 못했어요', 'skip', '재직자가 직접 써 본 결과.'],
]

const APIS = [
  ['212L01', '직업정보 목록', '직업 검색과 선택(492개)'],
  ['212D01', '직업정보 요약', '되는 길, 관련 학과·자격'],
  ['212D02', '직업정보 하는 일', '과업 원문, 관련 직업(인접 직업 후보)'],
  ['212D04', '임금·만족도·전망', '임금 범위, 직업 만족도, 경로 안내(재직자 설문 감소 응답)'],
  ['212D05', '능력·지식·환경', '인접 직업 유사도, 직업의 모습'],
  ['212D07', '업무활동', '공식 기준선 검증, 직업의 모습'],
  ['212L50', '직업사전 목록', '직업명이 맞는 직업사전 항목 찾기'],
  ['212D50', '직업사전 상세', '학력·숙련 기간·이어지는 직업'],
  ['215L11', '직무데이터사전', 'NCS 능력단위와 정의(과업 연결)'],
  ['310L01', '내일배움카드 훈련과정', 'AI 활용 과정 추천(실시간 조회)'],
  ['311L01', '사업주훈련 훈련과정', '회사를 거치는 과정 추천(실시간 조회)'],
  ['319L01', '공통코드: 훈련', 'NCS 대·중·소·세분류 코드'],
]

const LABELS = [
  ['사람 중심', 'E0', '도구를 붙여도 시간을 절반 이상 줄이기 어려워요. 몸으로 하는 일, 현장 판단, 대면 돌봄, 타인과의 합의가 핵심이에요.'],
  ['AI가 거드는 일', 'E1', '입력과 출력이 모두 글이고 생성형 AI만으로 끝나요.'],
  ['AI가 거드는 일', 'E2', '검색·파일·계산·코드 실행·음성·이미지 도구를 붙이면 시간을 절반 이상 줄일 수 있어요.'],
]

export default function Method({ appealUrl, onBack, backLabel = '홈' }) {
  return (
    <article className="doc method" aria-labelledby="doc-h">
      <nav className="crumb" aria-label="현재 위치">
        <ol>
          <li><button onClick={onBack}>{backLabel}</button></li>
          <li aria-current="page">진단 방법과 검증 결과</li>
        </ol>
      </nav>
      <h1 id="doc-h">진단 방법과 검증 결과</h1>
      <p className="doc-meta">기준일 {AS_OF}. 잘 된 값과 아직 부족한 값을 함께 적었어요.</p>

      <ul className="kpis" aria-label="서비스 규모">
        <li><b>492</b><span>고용24 직업</span></li>
        <li><b>3,689</b><span>판정한 과업</span></li>
        <li><b>3회</b><span>과업마다 판정</span></li>
        <li><b>12종</b><span>고용24 OpenAPI</span></li>
      </ul>

      <section className="doc-sec">
        <h2>1. 어떻게 진단하나요</h2>
        <ol className="method-steps">
          <li><strong>과업 나누기</strong><span>고용24 ‘하는 일’ 문장을 생성형 AI가 과업으로 나누고, 과업이 아닌 문장을 뺐어요. 원문 3,881개에서 3,689개를 판정했어요.</span></li>
          <li><strong>노출 판정</strong><span>“같은 품질을 유지하면서 이 과업 시간을 절반 이상 줄일 수 있는가?” 이 질문 하나로 과업마다 3번 판정해 가장 많이 나온 값을 써요. 3번이 다르면 ‘판단 갈림’으로 표시해요.</span></li>
          <li><strong>내 상황으로 다시 판정</strong><span>같은 직업도 일터마다 달라서, 한두 문장으로 상황을 적으면 AI가 과업 전체를 즉시 다시 판정해요. 직접 더한 과업은 ‘검증 전 판정’으로 표시해요.</span></li>
          <li><strong>NCS로 잇기</strong><span>과업 문장과 NCS 능력단위 정의를 AI가 비교해 이어요. 이 연결로 잡케어 역량 진단과 겹쳐 보고, 실제 훈련과정을 찾아요.</span></li>
          <li><strong>다음 행동</strong><span>기본은 ‘남아서 적응’이에요. AI 활용 과정, 90일 계획, 인접 직업 3개, 잡케어 연계를 함께 보여 드리고 고르는 건 본인이에요.</span></li>
        </ol>
        <p className="fine">사전 판정은 저장해 두고, 내 상황·직접 입력·다시 판단만 실시간으로 AI를 불러요. 판정 모델: anthropic/claude-sonnet-5-5(엔노이아 에이전트 v2), 경계 규칙 v0.2.</p>
      </section>

      <section className="doc-sec">
        <h2>2. 판정 기준</h2>
        <p>
          <span className="nb"><a href={PAPER} target="_blank" rel="noopener noreferrer">Eloundou 외(2023)</a>의</span> 노출 정의를 한국 직업정보 과업 문장에 맞게 고쳤어요.
          화면의 ‘AI 중심·AI 보조’는 사람이 검수만 하는지, 사람이 주도하고 AI가 거드는지를 나눈 것이에요.
        </p>
        <div className="table-wrap">
          <table>
            <thead><tr><th>화면 이름</th><th>기호</th><th>뜻</th></tr></thead>
            <tbody>
              {LABELS.map(([a, b, c]) => <tr key={b}><td>{a}</td><td data-k="기호">{b}</td><td data-k="뜻">{c}</td></tr>)}
            </tbody>
          </table>
        </div>
      </section>

      <section className="doc-sec">
        <h2>3. 검증 결과: 기획안의 목표와 비교</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>항목</th><th>목표</th><th>결과</th><th>상태</th></tr></thead>
            <tbody>
              {CHECKS.map(([a, b, c, s, note]) => (
                <tr key={a}>
                  <td>{a}<small className="chk-note">{note}</small></td><td data-k="목표">{b}</td><td data-k="결과">{c}</td>
                  <td data-k="상태"><span className={`badge ${STATE[s][1]}`}>{STATE[s][0]}</span></td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
        <ul className="doc-list">
          <li><strong>NCS 매칭 판정:</strong> 노출 과업 50개에 AI와 키워드가 고른 능력단위를 출처를 가리고 섞어 사람이 판정했어요. 1차는 ‘일부라도 쓰이면 적합’이라는 기준이 넓어 후보 230개 중 228개가 적합으로 나와 무효로 했어요. 2차는 ‘없으면 해낼 수 없을 때만’으로 좁히고 무관한 함정 12개를 섞었고, 함정을 고른 수는 0개였어요. 1위 후보가 서로 다른 41과업에서 AI만 맞은 경우가 15개, 키워드만 맞은 경우가 4개였어요(부호 검정 p≈0.02). 판정자는 1명이고, 키워드는 같은 후보를 겹치는 낱말 수로 줄 세운 근사 비교예요.</li>
          <li><strong>사람 판정 비교:</strong> 파일럿과 겹치지 않는 100과업을 AI 결과를 보지 않고 판정해 비교했어요. 사람은 28%, AI는 38%를 노출로 봐서 AI가 높게 보는 쪽으로 어긋나요. 그래서 줄일 수 있는 시간은 낙관적인 값일 수 있어요.</li>
          <li><strong>공식 기준선:</strong> AI와 무관한 고용24 업무활동 점수(정보처리형 − 신체·대면형)를 채점 전에 고정해 비교했어요. 직업 단위 방향 일치를 뜻하고, 실제 고용 변화를 예측하지는 않아요.</li>
          <li><strong>내 상황 민감도:</strong> 100개 직업에 ‘작은 사업장·종이 업무’ 상황을 넣으면 노출 비율이 45.7%에서 34.1%로 낮아졌고, 무관한 문장을 넣은 대조군에서는 판정이 바뀐 과업이 0.0%였어요. 사람 판정과의 일치가 나아졌다는 증거는 아니에요.</li>
          <li><strong>파일럿:</strong> 12개 직업 82과업의 첫 채점에서 노출 여부 일치율 81.7%, κ 0.63이었어요. 경계 규칙을 이 표본으로 만들었기 때문에 정식 수치로 쓰지 않아요.</li>
        </ul>
      </section>

      <section className="doc-sec">
        <h2>4. 과업에서 훈련으로 잇는 이유</h2>
        <p>직업 이름으로 찾으면 AI 활용 과정이 잘 보이지 않아요. AI가 거드는 과업의 일 성격으로 NCS를 찾으면 후보가 나와요. 노출 과업이 있는 직업 399개 중 379개를 이렇게 이었어요.</p>
        <div className="compare">
          <div><span>직업 분야로 찾기</span><b>1개</b><small>사회복지(0701) 2,334개 중 AI 과정</small></div>
          <div className="on"><span>과업 ‘보고서 작성·행정업무’로 찾기</span><b>168개</b><small>사무행정(02020302) 9,295개 중 AI 과정</small></div>
        </div>
        <p className="fine">사회복지사 예시. 내일배움카드, 90일 안 개강, 회차 포함, 10월 30일 실시간 조회. 과정명 글자 일치라 내용 적합도까지 보장하지는 않아요.</p>
      </section>

      <section className="doc-sec">
        <h2>5. 왜 생성형 AI가 꼭 필요한가요</h2>
        <p>뜻으로 잇는 일은 낱말 일치로 대신할 수 없었어요. 같은 과업 50개에서 가장 먼저 고른 능력단위가 실제로 맞는 비율을 사람이 판정한 결과예요.</p>
        <div className="compare">
          <div><span>키워드 검색 방식</span><b>58%</b><small>50과업 중 29개, 겹치는 낱말 수로 정렬</small></div>
          <div className="on"><span>생성형 AI 의미 연결</span><b>80%</b><small>50과업 중 40개, 출처를 가린 사람 판정</small></div>
        </div>
        <ul className="doc-list">
          <li><strong>직접 입력 해석:</strong> 직업사전에 없는 내 업무 문장과 내 상황은 미리 만든 표로 판정할 수 없어요.</li>
          <li><strong>과업 분리:</strong> 한 문장에 여러 일이 섞인 원문을 과업 단위로 나눠요.</li>
          <li><strong>의미 연결:</strong> 키워드 검색으로 ‘세무’를 찾으면 8건 중 1건이 스포츠에이전트였어요(기획 단계 조회). 과업과 능력단위 정의의 뜻을 비교해야 해요.</li>
        </ul>
      </section>

      <section className="doc-sec">
        <h2>6. 경로 안내 규칙</h2>
        <p>기본값은 ‘남아서 적응’이에요. 시간 가중 노출 비중이 62.5% 이상이고 재직자 전망 설문의 감소 응답이 50%를 넘으면 ‘이동 검토’도 앞에 함께 보여 드려요. 62.5%는 492개 직업 전수 채점의 상위 25% 경계이고, 일반 진단 기준으로 70개 직업이 해당해요. 이동 권고가 아니라 선택지예요.</p>
      </section>

      <section className="doc-sec">
        <h2>7. 쓰는 공공데이터 12종</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th>코드</th><th>데이터</th><th>쓰임</th></tr></thead>
            <tbody>
              {APIS.map(([a, b, c]) => <tr key={a}><td>{a}</td><td data-k="데이터">{b}</td><td data-k="쓰임">{c}</td></tr>)}
            </tbody>
          </table>
        </div>
        <p className="fine">출처: 고용24 OpenAPI(한국고용정보원). 직업·NCS 데이터는 한 번 받아 저장하고, 훈련과정만 실시간으로 조회해요. 잡케어 결과는 사용자가 직접 골라요. 모의데이터는 쓰지 않아요.</p>
      </section>

      <section className="doc-sec">
        <h2>8. 책임 있게 쓰기 위한 장치</h2>
        <ul className="doc-list">
          <li><strong>틀릴 수 있어요:</strong> 판정마다 근거를 보이고, ‘AI에게 다시 판단받기’와 <span className="nb"><a href={appealUrl} target="_blank" rel="noopener noreferrer">공식 이의 신청</a>을</span> 둬요.</li>
          <li><strong>불안을 키우지 않아요:</strong> 직업의 미래를 단정하지 않고, 노출 비중은 사람 몫 과업·다음 행동과 함께 보여 드려요.</li>
          <li><strong>결과는 본인만 봐요:</strong> 로그인이 없고 적은 문장은 저장하지 않아요. 사업주 공유 기능은 만들지 않았어요. 자세한 내용은 <span className="nb"><a href="#/privacy">개인정보 처리방침</a>에</span> 있어요.</li>
          <li><strong>AI 사용을 알려요:</strong> 인공지능기본법 제31조에 맞춰 시작 화면에서 알리고, AI가 쓴 문구에 ‘AI 작성’을 표시해요.</li>
        </ul>
      </section>

      <section className="doc-sec">
        <h2>9. 한계</h2>
        <ul className="doc-list">
          <li>새 표본 판정자가 1명(개발자)이라 κ 목표 달성을 주장하지 않아요. 기획안의 2인 판정은 진행하지 못했어요.</li>
          <li>재직자 사용자 테스트를 하지 못해 실제 사용 시간과 도움 정도는 측정값이 없어요.</li>
          <li>같은 계열 모델로 채점해서 다른 계열 LLM과의 비교는 하지 못했어요.</li>
          <li>기준선과 크게 어긋나는 직업의 사람 검토는 아직 하지 못했어요.</li>
          <li>과업과 능력단위의 연결은 근사치예요. 능력단위가 없는 직업은 과업 단위로 보여 드리고, 연결이 느슨하면 <span className="nb">‘판단 보류’로</span> 표시해요.</li>
          <li>시간 절감은 AI 중심 과업의 절반, AI 보조 과업의 4분의 1로 잡은 추정이에요. 측정값이 아니에요.</li>
          <li>재직자 설문의 감소 응답은 고용24 전망 문장과 방향이 다를 수 있어요.</li>
        </ul>
      </section>

      <section className="doc-sec">
        <h2>10. 고용24에 탑재한다면</h2>
        <p>첫 화면 ‘훈련 역량 강화’ 탭, 내일배움카드 과정 검색 결과, 잡케어 직업 상세 화면에 입구를 둘 수 있어요. 결과 화면에서 직업과 NCS 능력단위를 미리 채운 채 과정 신청과 잡케어로 이어지게 해요. 고용보험 직종코드 연동, 잡케어 자가진단 결과 연동, 훈련 신청 전환 측정은 탑재 단계 과제예요.</p>
      </section>
    </article>
  )
}
