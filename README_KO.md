# 피아노 월드 고인물 악보 허브

디스코드 고인물 채널에 악보를 올리면 10분 안에 월드의 "고인물" 악보 목록에 자동으로 들어갑니다.
(디스코드 → GitHub Actions 가 10분마다 채널을 읽어 `docs/sheets.txt` 를 갱신 → 월드가 입장할 때 내려받음)

## 올리는 법 (고인물용)
메모장(.txt)이나 메시지 맨 위에 이렇게 적고, 그 아래에 악보를 붙여 넣습니다.
```
제목: 벚꽃 엔딩
장르: K-POP
조옮김: -2

(여기부터 악보 글자 — midi-converter.arijan.dev 에서 Copy Text 한 그대로)
```
- **장르**: 클래식 / 뉴에이지 / K-POP / 애니 / OST 중 하나 → 월드 메인 곡 목록의 그 칸에 "고인물" 표시로 들어갑니다.
  안 적거나 다른 장르면 맨 오른쪽 **고인물** 칸에 들어갑니다. (칸마다 최근 20곡)
- **조옮김**: 적으면 곡을 열 때 자동으로 맞춰집니다. (Transposition: -2 처럼 영어로 적어도 됨, 없으면 0)
- 제목: 을 안 적으면 첫 줄(또는 파일 이름)을 제목으로 씁니다.

### 사진으로 올리기 (2026-12-10)
- midi-converter.arijan.dev 악보 화면을 **캡처한 사진**(png/jpg/webp)을 올려도 됩니다. 메시지에 `제목:` `장르:` `조옮김:` 을 같이 적으면 그대로 씁니다.
- 여러 장이면 **파일 이름 순서**대로 이어 붙입니다. 한 장이라도 못 읽으면 그 곡은 넣지 않습니다.
- 글자가 작거나 흐리면 못 읽을 수 있어요. **크게, 선명하게** 캡처해 주세요. (자신 없는 글자가 2% 넘으면 건너뜀)
- 사진 읽기는 처음 한 번만 하고 결과는 docs/ocr_cache.json 에 저장됩니다.
- 길면 디스코드가 자동으로 `message.txt` 파일로 바꿔도 됩니다.
- 메시지를 지우면 다음 동기화 때 월드에서도 빠집니다. 고칠 땐 메시지를 수정하면 됩니다.
- 이미 월드에 들어와 있는 사람은 다시 들어와야 새 곡이 보입니다.

## 처음 한 번 설정 (사장님)
1. **GitHub 저장소 만들기**: 이 폴더 내용을 새 공개(Public) 저장소에 올립니다.
2. **GitHub Pages 켜기**: 저장소 Settings → Pages → Source: `Deploy from a branch`, Branch: `main` / 폴더 `/docs`.
   주소는 `https://<아이디>.github.io/<저장소이름>/sheets.txt` 가 됩니다. (github.io 는 VRChat 신뢰 주소라 따로 허용 설정이 필요 없습니다)
3. **디스코드 봇 만들기**: https://discord.com/developers/applications → New Application → Bot
   - `MESSAGE CONTENT INTENT` 켜기 (메시지 내용을 읽으려면 필요)
   - Reset Token 으로 토큰 복사 (남에게 절대 보여주지 말 것)
   - OAuth2 → URL Generator: scope `bot`, 권한 `View Channels` + `Read Message History` → 나온 링크로 내 서버에 초대
4. **고인물 채널**: 고인물 역할만 글을 쓸 수 있게 채널 권한 설정. 봇은 읽기만 하면 됩니다.
   채널 ID: 디스코드 설정 → 고급 → 개발자 모드 켜기 → 채널 우클릭 → ID 복사
5. **GitHub Secrets**: 저장소 Settings → Secrets and variables → Actions → New repository secret
   - `DISCORD_TOKEN` = 봇 토큰
   - `DISCORD_CHANNEL_ID` = 채널 ID
6. Actions 탭 → `sync-sheets` → `Run workflow` 로 한 번 돌려 보고 `docs/sheets.txt` 가 채워지는지 확인.
7. 월드: `Lounge/UserSheets` 의 **Hub Url** 에 2번 주소를 넣고 다시 업로드.

## 참고
- GitHub 의 예약 실행은 몇 분씩 늦어질 수 있습니다. 급하면 Actions 탭에서 수동 실행.
- 저장소가 60일 동안 아무 변화가 없으면 GitHub 이 예약 실행을 멈춥니다 → Actions 탭에서 다시 켜면 됩니다.
