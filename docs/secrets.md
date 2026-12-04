# Secret 이름과 키

운영자는 승인된 절차로 `team4`에 Secret을 등록합니다. 키 목록은 [secrets.example.yaml](secrets.example.yaml)에 있습니다. 값은 Git 외부에서 관리합니다.

| 이름 | 키 | 사용처 |
| --- | --- | --- |
| `release-guard-database` | `POSTGRESQL_USER`, `POSTGRESQL_PASSWORD`, `POSTGRESQL_DATABASE` | PostgreSQL 초기화 및 연결 |
| `release-guard-postgrest` | `PGRST_DB_URI` | PostgREST의 DB 연결. 호스트는 `release-guard-database`를 사용합니다. |
| `ghcr-pull` | `.dockerconfigjson` | Frontend와 Backend ServiceAccount를 통한 GHCR 이미지 Pull |

v2 Release의 GitOps 저장소 쓰기 자격 증명은 v2 저장소의 GitHub Actions Secret `GITOPS_PUSH_TOKEN`으로 등록합니다. 비공개 GitOps 저장소를 읽는 Argo CD 자격 증명은 인스턴스의 저장소 연결 설정으로 관리합니다.
