# Secret 이름과 키

운영자는 승인된 절차로 `team4`에 Secret을 등록합니다. 키 목록은 [secrets.example.yaml](secrets.example.yaml)에 있습니다. 값은 Git 외부에서 관리합니다.

| 이름 | 키 | 사용처 |
| --- | --- | --- |
| `release-guard-database` | `POSTGRESQL_USER`, `POSTGRESQL_PASSWORD`, `POSTGRESQL_DATABASE` | PostgreSQL 초기화 및 연결 |
| `release-guard-postgrest` | `PGRST_DB_URI` | PostgREST의 DB 연결. 호스트는 `release-guard-database`를 사용하며 로그인 역할은 `rg_authenticator`입니다. |
| `rg-v2-auth` | `token` | Backend 관리 API 인증(`RG_TOKEN`). 32자 이상입니다. |
| `rg-v2-probe-auth` | `token` | Backend의 Probe 호출 인증(`RG_PROBE_TOKEN`). 32자 이상입니다. |
| `rg-v2-customer-auth` | `password` | 테스트 네임스페이스 `team4-rg-test`의 `customer-db` 비밀번호입니다. `team4`가 아니라 `team4-rg-test`에 등록합니다. |
| `rg-v2-probe-auth`(`team4-rg-test`) | `token` | 테스트 네임스페이스의 앱 Probe 컨테이너가 읽습니다. `team4`의 같은 이름 Secret을 복사하며 값이 같아야 합니다. |
| `rg-v2-jwt-auth` | `secret` | Backend의 JWT 서명(`RG_JWT_SECRET`)과 PostgREST의 JWT 검증(`PGRST_JWT_SECRET`)에 같은 값을 씁니다. 32자 이상입니다. |
| `ghcr-pull` | `.dockerconfigjson` | Frontend와 Backend ServiceAccount를 통한 GHCR 이미지 Pull |

`rg_authenticator`는 `0001` 마이그레이션이 비밀번호 없이 만든 로그인 역할입니다. 마이그레이션 적용 후 승인된 절차로 비밀번호를 등록하고 `release-guard-postgrest`의 `PGRST_DB_URI`에 같은 값을 반영합니다. 토큰과 비밀키 값은 PR, 로그, 메신저에 남기지 않습니다.

v2 Release의 GitOps 저장소 쓰기 자격 증명은 v2 저장소의 GitHub Actions Secret `GITOPS_PUSH_TOKEN`으로 등록합니다. 비공개 GitOps 저장소를 읽는 Argo CD 자격 증명은 인스턴스의 저장소 연결 설정으로 관리합니다.
