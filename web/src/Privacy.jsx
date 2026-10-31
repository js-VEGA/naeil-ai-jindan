// 개인정보 처리방침 및 이용 안내(#/privacy). 실제 코드가 하는 일만 적는다(web/api/*.py 와 맞춰 둘 것).
// 근거: 개인정보 보호법 제30조(처리방침 공개), 개인정보보호위원회 '개인정보 처리방침 작성지침'(2025.4 개정),
//       인공지능기본법 제31조(생성형 AI 사전 고지·결과물 표시, 2026.1.22 시행). 바꾸면 docs/PRIVACY_NOTES.md 도 고친다.
const EFFECTIVE = '2026년 10월 30일'

export default function Privacy({ appealUrl, onBack, backLabel = '홈' }) {
  return (
    <article className="doc" aria-labelledby="doc-h">
      <nav className="crumb" aria-label="현재 위치">
        <ol>
          <li><button onClick={onBack}>{backLabel}</button></li>
          <li aria-current="page">개인정보 처리방침</li>
        </ol>
      </nav>
      <h1 id="doc-h">개인정보 처리방침 및 이용 안내</h1>
      <p className="doc-meta">시행일 {EFFECTIVE}</p>

      <section className="card doc-sum" aria-label="한눈에 보기">
        <h2>한눈에 보기</h2>
        <ul>
          <li><strong>회원가입·로그인이 없습니다.</strong> 이름·연락처·생년월일을 받지 않습니다.</li>
          <li><strong>적은 문장은 저장하지 않습니다.</strong> 하는 일 설명·내 상황·이의·직접 더한 과업은 AI 판정에만 쓰고 데이터베이스나 <span className="nb">기록(로그)에</span> 남기지 않습니다.</li>
          <li><strong>쿠키·광고·방문 분석 도구를 쓰지 않습니다.</strong></li>
          <li>고른 시간·역량은 내 브라우저 화면에만 있고, 창을 닫으면 사라집니다.</li>
        </ul>
      </section>

      <section className="doc-sec">
        <h2>1. 처리하는 정보, 목적, 보유 기간</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th scope="col">정보</th><th scope="col">목적</th><th scope="col">보유 기간</th></tr></thead>
            <tbody>
              <tr><td>직접 적은 문장(하는 일로 직업 찾기, 내 상황, 판정 이의, 직접 더한 과업)</td><td data-k="목적">AI 판정·설명 생성</td><td data-k="보유 기간">저장하지 않음. 같은 요청을 다시 보낼 때를 대비해 <b>판정 결과</b>만 서버 메모리에 최대 10분(원문은 보관하지 않고 구분용 <span className="nb">해시값만 사용)</span></td></tr>
              <tr><td>접속 IP 주소</td><td data-k="목적">과도한 호출 방지(시간당 이용 <span className="nb">횟수 제한)</span></td><td data-k="보유 기간">서버 메모리에서 횟수만 세고 최대 1시간 뒤 삭제. 기록하지 않음</td></tr>
              <tr><td>접속 기록(요청 시각·주소·응답 <span className="nb">상태 등)</span></td><td data-k="목적">서비스 운영·장애 확인</td><td data-k="보유 기간">호스팅 사업자(Vercel)가 자동 생성. 현재 요금제의 실행 기록은 1시간 보관</td></tr>
              <tr><td>고른 직업, 시간 비중, 역량 선택</td><td data-k="목적">화면 계산</td><td data-k="보유 기간">내 브라우저 안에서만 처리, 서버로 보내지 않음</td></tr>
            </tbody>
          </table>
        </div>
        <p className="fine">90일 계획을 만들 때는 과업 이름·줄어드는 시간·화면의 훈련과정 목록(과 적어 둔 내 상황)을 AI에 보냅니다. 고용24 OpenAPI를 부를 때는 직업명·NCS 코드만 보내고 사용자 정보는 보내지 않습니다.</p>
      </section>

      <section className="doc-sec">
        <h2>2. 개인정보를 넣지 마세요</h2>
        <p>회사명·실명·연락처처럼 나를 알아볼 수 있는 내용은 적지 마세요. 전화번호·이메일·주민등록번호 형태는 서버가 받지 않고 지우라고 안내합니다. 이 서비스는 개인정보를 일부러 수집하지 않으므로, 만 14세 미만 아동의 개인정보도 수집하지 않습니다.</p>
      </section>

      <section className="doc-sec">
        <h2>3. 처리를 맡기는 곳과 국외 처리</h2>
        <div className="table-wrap">
          <table>
            <thead><tr><th scope="col">맡기는 곳</th><th scope="col">하는 일</th><th scope="col">위치</th></tr></thead>
            <tbody>
              <tr><td>Vercel Inc.</td><td data-k="하는 일">웹 화면 제공, 서버 함수 실행</td><td data-k="위치">미국 등(국외)</td></tr>
              <tr><td>엔노이아(대회 운영사무국 제공 생성형 AI 플랫폼)</td><td data-k="하는 일">적은 문장의 AI 판정·직업 찾기. 모델은 Anthropic Claude</td><td data-k="위치">AI 모델 처리 과정에서 국외(미국 등)에서 처리될 수 있음</td></tr>
              <tr><td>Google(설문지)</td><td data-k="하는 일">공식 이의 신청. 직접 양식을 연 경우에만</td><td data-k="위치">Google 정책에 따름(국외)</td></tr>
            </tbody>
          </table>
        </div>
        <p className="fine">적은 문장은 판정이 끝나면 이 서비스가 따로 보관하지 않습니다. 각 사업자의 처리는 해당 사업자의 개인정보 처리방침을 따릅니다.</p>
      </section>

      <section className="doc-sec">
        <h2>4. 쿠키와 행태정보</h2>
        <p>쿠키, 맞춤형 광고, 방문 분석 도구(예: 구글 애널리틱스)를 쓰지 않습니다. 글꼴(Pretendard GOV)도 이 사이트에서 직접 내려받아 외부 글꼴 서버로 요청을 보내지 않습니다.</p>
      </section>

      <section className="doc-sec">
        <h2>5. 이용자의 권리</h2>
        <p>이 서비스는 적은 문장과 진단 결과를 저장하지 않아 열람·정정·삭제할 기록이 남지 않습니다. 공식 이의 신청 양식에 적은 내용은 아래 문의 양식으로 삭제를 요청할 수 있고, 요청을 받으면 지체 없이 지웁니다.</p>
      </section>

      <section className="doc-sec">
        <h2>6. 안전하게 지키는 방법</h2>
        <ul className="doc-list">
          <li>고용24·AI 인증키는 서버에만 두고 브라우저로 내려보내지 않습니다.</li>
          <li>모든 통신은 암호화(HTTPS)합니다.</li>
          <li>적은 문장은 AI에게 ‘자료’로만 전달해 그 안의 지시를 따르지 않게 하고, 이용 횟수를 제한합니다.</li>
        </ul>
      </section>

      <section className="doc-sec">
        <h2>7. 생성형 AI 사용 안내</h2>
        <p>인공지능기본법 제31조에 따라 알립니다. 하는 일로 직업 찾기, 과업 판정과 한 문장 근거, 내 상황 반영, 다시 판단받기, 과업–NCS 능력단위 연결, 90일 계획 초안은 생성형 AI(Anthropic Claude, 엔노이아 플랫폼)가 만듭니다. 화면에서 AI가 쓴 글에는 <span className="nb"><span className="tag ai">AI 작성</span>을</span> 붙입니다.</p>
        <p>AI 판정은 틀릴 수 있습니다. 사람이 직접 판정한 100개 과업과 비교하면 78%가 같았고, AI가 노출을 더 높게 보는 편이었습니다. 3번 판정이 갈린 과업에는 ‘판단 갈림’을 표시하고, 판정마다 다시 판단받기와 공식 이의 신청을 둡니다.</p>
      </section>

      <section className="doc-sec">
        <h2>8. 이용 안내와 책임의 한계</h2>
        <ul className="doc-list">
          <li>진단은 과업마다 ‘같은 품질로 시간을 절반 이상 줄일 수 있는가’를 본 참고 정보입니다. 직업의 미래나 일자리 변화를 예측하지 않으며, 진로·이직 결정의 유일한 근거로 쓰지 마세요.</li>
          <li>직업·임금·전망·훈련과정 정보의 출처는 고용24 OpenAPI(한국고용정보원)이며, 전망 문장은 고용24 문장을 말투만 바꿔 옮긴 것입니다. 훈련과정의 신청 조건과 일정은 고용24에서 다시 확인하세요.</li>
          <li>고용24 OpenAPI를 활용한 해커톤 출품작이며, 고용24·한국고용정보원의 공식 서비스가 아닙니다. 심사 기간(2026년 11월 19일)까지 운영하고, 이후에는 바뀌거나 중단될 수 있습니다.</li>
        </ul>
      </section>

      <section className="doc-sec">
        <h2>9. 문의와 개인정보 보호책임자</h2>
        <p>개인정보 보호책임자: 서비스 개발자(1인 참가팀). 개인정보·서비스 문의와 삭제 요청은 아래 양식으로 받습니다.</p>
        <a className="btn ghost sm" href={appealUrl} target="_blank" rel="noopener noreferrer">문의 양식 열기</a>
        <p className="fine">개인정보 침해 신고·상담: 개인정보침해신고센터(국번 없이 118, privacy.kisa.or.kr), 개인정보 분쟁조정위원회(1833-6972, www.kopico.go.kr)</p>
      </section>

      <section className="doc-sec">
        <h2>10. 바뀔 때</h2>
        <p>이 방침을 바꾸면 이 화면에 시행일과 함께 알립니다. 이전 방침은 없습니다(최초 시행 {EFFECTIVE}).</p>
      </section>
    </article>
  )
}
