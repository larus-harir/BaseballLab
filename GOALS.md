# BaseballLab 목표

BaseballLab은 KBO 감독 게임, 선수 가상 대결, AI 전략 연구가 공통 야구 자료와 계산 서비스를 사용하는 플랫폼이다. 프로젝트의 이전 방향과 연구 철학은 [프로젝트 길잡이](docs/PROJECT_COMPASS.md)에 정리돼 있다.

## KBO 감독 게임

- 구단 만들기부터 영입, 라인업, 시즌 결산까지 한 번의 플레이로 갈 수 있게 한다. 야구장과 전광판은 경기 상황을 파악할 수 있도록 쓰고, 보통 경기는 빠르게 진행한다.
- 영입과 기용, 훈련과 성장은 저마다 얻는 것과 포기하는 것이 보여야 한다. 성장 효과는 경기 계산에 반영하고, 경기 장면과 선수 기록은 실제 게임 결과에서 가져온다.
- 한 시즌의 선택과 재능 발견이 주전 기용과 성적에 이어지고, 우승·육성·개인 성과가 감독의 역대 시즌에 남아야 한다.
- 감독 커리어에서는 같은 구단과 선수단을 최대 10시즌 운영하며 한국시리즈 3연패에 도전한다. 오프시즌의 영입과 세대교체가 보직 경쟁과 다음 시즌에 영향을 준다.
- 열 구단의 선수 소속과 등록·이동은 같은 원장을 사용한다. 선수 자격과 이동 제한에는 시작 시점의 규정을 적용하고, 가상 선수의 이력과 게임용 확률을 구분해 기록한다.
- 1군 백업은 당장 필요한 자리를 메우고, 육성 선수는 다음 시즌의 전력을 준비한다. 육성 명단의 훈련 성과는 콜업 후 실제 경기에서 드러난다.
- 144경기와 연전, 선수 운영 시점을 일관되게 운영한다. 진행 속도만 다르고 감독의 선택이 같을 때 성적과 기록도 같아야 한다. 저장 시즌은 완료한 경기부터 이어간다.
- 초행 경로, 모바일·키보드 조작, 우승과 탈락을 브라우저에서 확인한다. 플레이 경험은 구체적인 결정과 결과를 근거로 평가하며, 독립 평가 여부를 분명히 밝힌다.

## Stable responsibilities

- BaseballLab is the executable statistical player matchup program and owner of
  shared data, probability contracts and simulation services.
- Match studies one shared offense policy and one shared pitching policy across both self-play roles and all available modern league data. Default pitch-game v8 uses one unified learning path starting at 2010. **Never exclude an entire season because tracking fields are missing.** Keep all usable pitch/count/contact/native-runner observations; mask unavailable features and open only evidence-supported detailed actions. Current native worlds are MLB2010–2026/KBO2016–2026/NPB2019–2026; earlier KBO2010–2015 and NPB2015–2018 season totals enter only past-season context, never fabricated pitch transitions. KBO2023–2026 uses the pinned public slothman3878 release, 720 regular games/year; preserve the older full source and Lotte directional supplement without double-counting pitches. Keep units, source coordinate frames, fit-only speed bands and chronological holdouts. Seasons without PBP cannot become invented full-game worlds. Give leagues equal practice opportunity and cycle years. Results show unified choices, coverage and identical-state preference changes, not A/B rankings or global-optimality claims. Preserve archived v1–v5 results/checkpoints/assets and their meaning, all originals and the separate existing inning study. Main settings must not split tracking/nontracking teaching into different modes. Terminal-win PPO uses a learned value baseline and bounded on-policy reuse; never force a desired strategy proportion or reward baseball stats. Keep ordered string action labels in new checkpoints and sync shared actor/value states. Data/code-bound immutable validation statistics may be packaged for reuse; policy/value weights stay private. Result screens pool all runs and leagues: summed executed choices, paired same-state mean preferences and an always-visible count table. Preserve independent run boundaries in artifacts; never present averaged policies as one continuously trained model. Shared pitch factors retain every joint-action residual. Outcome associations and pre-update win advantages may explain measured signals, never fabricated thoughts or causal claims. A small or mixed change is a valid observation, not proof of successful learning. Failed jobs offer retry.
- EraMatch is the unified MLB/KBO player matchup experience; retain legacy
  project=baseball identifiers and /baseball compatibility. The supplied KBO assignment remains a distinct calculation mode.
  Reproduction and improved candidates share the same engine, with different
  versions and evidence states. It is not AI-versus-human history research.
- The user's subsequent correction makes the supplied KBO season statistics
  application defaults. Ship only whitelisted derived matchup/training counts as package
  data; a fresh EraMatch must work offline without upload or manual connection.
  Do not ship the original ZIP/CSV/code/HWP or biographical CSV columns.
