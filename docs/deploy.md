# ROSA 배포와 검증

Argo CD는 `release-guard-gitops`의 `main`에 있는 `deploy/rosa`를 읽어 `team4`에 배포합니다. GitHub Actions는 이미지와 설정을 GitOps 저장소에 반영합니다. `release-state.yaml`의 `sourceCommit`은 마지막 정상 반영 릴리스의 소스 커밋입니다. 이 갱신은 v2 Release 워크플로(`github-actions[bot]`)가 `main`에 직접 Push하며 2026-12-07 Release에서 동작을 확인했습니다. `fixture`는 테스트 이미지 반영 여부를 나타냅니다. 두 값은 Release에서 갱신하는 메타데이터입니다.

## 이미지 선택과 검증 상태

| 대상 | 고정 기준 | 검증 상태 |
| --- | --- | --- |
| Frontend, Backend | GHCR의 Release Digest | 초기 Digest는 자리표시자입니다. 첫 배포 전에 실제 Digest로 교체합니다. |
| PostgreSQL 16 | SCL CentOS Stream 9 이미지 Digest | 확정 명세에 구 testbed의 ROSA Arbitrary UID 호환 확인이 기록되어 있습니다. 현재 매니페스트의 실행은 UNVERIFIED입니다. |
| PostgREST | 구 testbed의 ROSA 동작 확인 이미지 Digest | 태그는 미확인입니다. 현재 매니페스트의 실행은 UNVERIFIED입니다. |
| Gatus | 계획서의 v5.25.0 Digest | 현재 매니페스트의 실행은 UNVERIFIED입니다. |

Frontend와 PostgREST는 각각 2개 복제본을 순차 교체합니다. 단일 Backend와 Gatus는 중복 처리를 막기 위해 기존 Pod를 종료한 뒤 새 Pod를 시작합니다. PostgreSQL은 1Gi PVC를 쓰는 단일 StatefulSet이며 교체 중 접속이 끊깁니다.

## 서비스 계약과 운영 가정

- Backend는 8080의 `/healthz`를 Readiness로 사용합니다. 이 경로는 HTTP 프로세스 응답만 확인하며 DB와 검사 엔진 상태는 보장하지 않습니다. 환경변수와 Secret 참조, Role과 RoleBinding은 v2 `team-docs/spec/deployment.md`와 `team-docs/parts/backend.md`의 요구사항을 따릅니다. `RG_AUTH_MODE`는 문서 권장값 `admin`으로 두었으며 팀 합의 후 확정합니다. `RG_IMAGE`는 `deploy/rosa`의 `replacements`가 Backend 이미지 Digest와 같은 값으로 채웁니다.
- Backend ServiceAccount 토큰을 활성화합니다. Backend가 만드는 테스트 앱과 `rg-v2-profile-*` NetworkPolicy는 `team4`와 분리한 네임스페이스 `team4-rg-test`에 둡니다. Backend의 `NAMESPACE`가 이 값을 가리키며, Backend는 `team4`에서 Deployment와 Service를 만들 권한이 없습니다.
- 테스트 네임스페이스의 Role과 RoleBinding은 `deploy/testbed/`에 있습니다. Argo CD 관리 범위(`team4`) 밖이므로 사용자가 `oc apply -n team4-rg-test -f deploy/testbed/`로 한 번 적용합니다. RoleBinding의 주체는 `team4`의 ServiceAccount `release-guard-backend`입니다.
- 테스트 네임스페이스에는 Secret `ghcr-pull`과 `rg-v2-probe-auth`를 `team4`에서 복사하고, `rg-v2-customer-auth`(`customer-db`의 비밀번호, 키 `password`)를 새로 만듭니다. `rg-v2-probe-auth`는 앱에 붙는 Probe 컨테이너가 읽으며 Backend의 `RG_PROBE_TOKEN`과 같은 값이어야 합니다. 없으면 앱 Pod가 `CreateContainerConfigError`로 멈춥니다. 값은 Git에 남기지 않습니다.
- Argo CD의 AppProject는 `team4`의 Role과 RoleBinding을 관리하지 않으므로 허용 목록에서 두 종류를 제거했습니다. Backend가 `team4`에서 앱을 만들 권한이 없도록 `team4`의 `release-guard-backend` Role과 RoleBinding도 삭제합니다.
- Backend의 Egress는 제한하지 않습니다(Ingress 정책만 있음). Backend가 만드는 앱의 Egress는 `rg-v2-profile-*` 정책이 제한합니다.
- Frontend는 8080의 `/`를 제공하며 내부 API 호출을 프록시한다고 가정합니다. PostgREST는 3000에서 수신하며 `api` 스키마를 노출하고 `rg-v2-jwt-auth`의 비밀키로 JWT를 검증합니다. `web_anon` 익명 역할은 쓰지 않습니다. 관리 포트 3001의 `/ready`를 Readiness로 사용하며 해당 포트는 Service에 포함하지 않습니다. 고정 이미지의 `PGRST_ADMIN_SERVER_PORT` 및 `/ready` 지원은 UNVERIFIED입니다.
- NetworkPolicy는 Ingress 기준으로 같은 네임스페이스의 지정 컴포넌트와 `policy-group.network.openshift.io/ingress: ""` 레이블이 붙은 네임스페이스의 Router가 Frontend에 접근하도록 허용합니다. 외부 연계 및 DNS 목적지가 확정되면 Egress 계약도 검토합니다.

## 데이터베이스 마이그레이션과 설정 갱신

v2 Release는 `database/migrations/NNNN_이름.sql`을 GitOps의 `components/database/config/`로 복사합니다. v2 Release가 `components/database/kustomization.yaml`의 ConfigMap 생성기 `files` 목록도 자동으로 갱신합니다. Gatus 설정은 `components/monitoring/config/config.yaml`에 복사합니다. ConfigMap 해시가 바뀌면 해당 워크로드가 교체되며, DB 설정을 바꾸면 PostgreSQL Pod가 재시작됩니다. StatefulSet 삭제와 축소 시 PVC를 보존합니다.

- `0001_이름.sql`은 빈 DB에 필요한 역할과 스키마의 기준선입니다. 객체 소유자를 지정하고 앱 사용자에게 접근 권한을 `GRANT`로 부여합니다. 적용할 SQL이 아직 없는 경우 설정 디렉터리의 `README.txt`만 유지합니다.
- `0002_`부터 번호를 건너뛰거나 중복하지 않고 증가시킵니다. 증분은 앞으로만 적용합니다. 이전 앱 버전이 계속 동작하도록 먼저 스키마를 확장하고(expand), 이전 앱으로 되돌릴 필요가 없을 때 제거하거나 제약을 강화합니다(contract).
- 러너는 advisory lock을 잡은 뒤 번호순으로 실행합니다. SQL과 `public.schema_migrations` 기록은 파일마다 한 트랜잭션에서 커밋됩니다. 적용된 파일의 SHA256이 다르면 오류로 종료하므로 파일을 수정하는 대신 새 번호를 추가합니다. `CREATE INDEX CONCURRENTLY`처럼 트랜잭션 밖에서만 실행할 수 있는 구문, 트랜잭션 제어 구문, psql 메타 명령은 지원하지 않습니다.
- Orchestrator는 고정 Digest 이미지와 임의 UID로 Docker에서 최초 적용, 재시작 시 중복 방지, 증분 적용, 적용 파일 수정 거부, 중간 실패 시 롤백과 재시도를 확인했습니다. 검증에는 bind mount를 사용했습니다. 실제 ConfigMap 볼륨, PVC의 `fsGroup`, Secret 주입은 UNVERIFIED입니다.

### 마이그레이션 실패 복구

1. 운영자가 `oc logs -n team4 release-guard-database-0`으로 실패한 파일과 원인을 확인합니다. 현재 컨테이너 로그에 원인이 없으면 `--previous`로 직전 컨테이너 로그를 확인합니다.
2. 실패 트랜잭션이 롤백되어 아직 적용되지 않은 파일을 같은 번호로 수정합니다. 적용된 파일은 수정하지 않습니다.
3. 수정된 SQL을 GitOps에 반영하고 동기화합니다. ConfigMap 해시가 바뀌면 StatefulSet이 DB Pod를 교체합니다. 새 Pod의 로그와 Ready 상태를 확인합니다.

## 정적 검증

Python 3.12 환경에 `python3 -m pip install -r scripts/requirements.txt`로 정책 검사 의존성을 설치합니다. Linux에서는 `scripts/install-validation-tools.sh <bin-directory>`로 SHA256을 검증한 Kustomize v5.8.3, kubeconform v0.8.0, kube-linter v0.8.3을 설치하고 해당 디렉터리를 `PATH`에 추가합니다.

`scripts/validate.sh`는 ROSA Overlay를 렌더링하고 Kubernetes 1.35.0 스키마 기준으로 검사합니다. Route, Application, AppProject는 자체 정책 검사에서 확인합니다. 워크로드 검사 목록은 `.kube-linter.yaml`에서 관리합니다.

| 호출 | 자리표시자 Digest | Fixture |
| --- | --- | --- |
| `scripts/validate.sh` | 경고 | 거부 |
| `scripts/validate.sh --strict` | 거부 | 거부 |
| `scripts/validate.sh --allow-fixture` | 경고 | 허용 |
| `scripts/validate.sh --strict --allow-fixture` | 거부 | 허용 |

GitOps CI는 옵션 없이 검사합니다. v2의 Fixture 릴리스는 `release-fixture` 브랜치에서 `--strict --allow-fixture`를 사용합니다. 로컬 단위 테스트는 `PYTHONDONTWRITEBYTECODE=1 python3 -m unittest discover -s scripts -p 'test_*.py'`로 실행합니다.

## 최초 동기화와 배포 확인

1. Argo CD 인스턴스 확인 후 `argocd/`의 `metadata.namespace`를 실제 인스턴스에 맞게 변경합니다. 현재 값은 `team4`입니다. 인스턴스가 `team4` 밖에 있으면 AppProject는 제어 평면 네임스페이스에 둡니다. Application을 `team4`에 두려면 인스턴스에 해당 네임스페이스를 허용하고 AppProject의 `spec.sourceNamespaces`에 `team4`를 추가합니다. 대상 네임스페이스 `team4`의 존재, 기본 StorageClass, Argo CD의 비공개 Git 저장소 접근 권한을 확인합니다.
2. Secret 등록, 기준선 및 증분 SQL 준비, Frontend 및 Backend 실사용 Digest 반영을 확인합니다. [Secret 이름과 키](secrets.md)

   Backend와 PostgREST 변경 반영 순서는 다음과 같습니다. PostgREST는 `api` 스키마와 `rg_authenticator` 역할이 있어야 기동하므로 순서를 지킵니다.
   1. 이 변경을 `main`에 병합하기 전에 Application의 자동 Sync가 꺼져 있는지 확인합니다. 켜져 있으면 병합 즉시 PostgREST가 전환되어 DB 준비를 앞지르므로 먼저 수동 Sync로 되돌립니다.
   2. Secret 3종(`rg-v2-auth`, `rg-v2-probe-auth`, `rg-v2-jwt-auth`)을 등록합니다.
   3. `0001` 마이그레이션이 적용된 DB를 확인하고 `rg_authenticator` 비밀번호를 등록한 뒤 `release-guard-postgrest`의 `PGRST_DB_URI`를 맞춥니다.
   4. 변경된 AppProject를 적용합니다.
   5. Backend와 PostgREST를 동기화합니다. 기존 PostgREST 설정(`public`, `web_anon`)과 호환되지 않으므로 DB 준비 전에 PostgREST만 먼저 동기화하지 않습니다.
   6. v2 `backend/generate.py`가 만드는 `team-testbed.json`(기본 Egress 거부, `rg-v2-profile-*` 정책 6개, 업무 서비스와 샘플 앱)을 담당자와 확인한 뒤 최초 1회 적용합니다. Argo CD 지속 Sync 대상에 넣지 않습니다. 이 단계가 없으면 Backend가 관리할 정책이 없어 검사가 동작하지 않습니다.
   7. Backend 확인은 `/healthz`만으로 끝내지 않습니다. 인증된 `/api/state`에서 `fresh`, `pending`, `worker_error`와 실제 검사 결과(PASS, FAIL, UNKNOWN)를 확인합니다.
3. 승인 후 AppProject와 Application을 등록하고 첫 Sync를 수동으로 실행합니다. Argo CD에서 대상 Git 커밋과 `Synced`, `Healthy`를 확인합니다.
4. Frontend와 PostgREST의 Ready 복제본이 각각 2개인지 확인합니다. Backend, PostgreSQL, Gatus는 각각 1개입니다. PVC의 `Bound` 상태, HTTPS Route와 HTTP 리디렉션, 내부 연결, Gatus 대상 응답을 확인합니다. Router의 실제 유입 경로와 Ingress 네임스페이스 레이블이 Frontend NetworkPolicy와 맞는지 확인합니다.
5. 최초 Sync 검증 후 승인받아 `application-autosync.patch.yaml`을 적용합니다. 자동 Sync와 Self-Heal이 활성화되며 자동 Prune은 꺼져 있습니다. 사용하지 않는 해시 ConfigMap은 참조를 확인한 뒤 승인된 절차로 정리합니다.

Tenant 등 배포 대상을 추가하려면 AppProject의 `spec.destinations`에 대상 서버와 네임스페이스를 명시한 항목을 추가합니다. 현재 허용 대상은 `team4`입니다.

## 테스트 앱 생성과 정리

테스트 앱(Deployment 13, Service 13, NetworkPolicy 7)은 Backend가 실행 중에 바꾸므로 Argo CD에 등록하지 않고 `team4-rg-test`에 직접 적용합니다. 모든 명령은 사용자 승인 후 운영자가 실행합니다.

1. 네임스페이스 `team4-rg-test`를 만들고 `deploy/testbed/`의 Role과 RoleBinding을 적용합니다: `oc apply -n team4-rg-test -f deploy/testbed/`
2. Secret을 등록합니다. 값은 출력하거나 Git에 남기지 않습니다.
   - `ghcr-pull`과 `rg-v2-probe-auth`: `team4`의 같은 이름 Secret을 복사합니다. `rg-v2-probe-auth`는 Backend의 `RG_PROBE_TOKEN`과 값이 같아야 합니다.
   - `rg-v2-customer-auth`: 키 `password`에 새 무작위 값을 등록합니다.
3. v2 `backend/generate.py`를 다음 환경변수로 실행해 `team-testbed.json`을 만듭니다. 이미지는 모두 Digest로 고정하고 `latest`가 없는지 확인합니다.
   - `NAMESPACE=team4-rg-test`, `RG_BUILT=1`, `RG_AUTH_MODE=admin`, `RG_IMAGE_PULL_SECRET=ghcr-pull`
   - `RG_IMAGE`: Backend 이미지 Digest(`deploy/rosa/kustomization.yaml`의 값과 동일)
   - `RG_PG_IMAGE`: PostgreSQL 이미지 Digest(기본값이 `latest`이므로 반드시 지정)
4. `oc apply -n team4-rg-test -f team-testbed.json --dry-run=server`로 확인한 뒤 같은 명령에서 `--dry-run`을 빼고 적용합니다.
5. Pod가 모두 Ready인지 확인하고 Backend `/api/state`에서 앱 6개와 검사 36개 경로의 결과를 확인합니다.
6. 정리: `oc delete deploy,svc,networkpolicy -n team4-rg-test -l app.kubernetes.io/part-of=releaseguard-v2`. 되돌리려면 3단계와 4단계를 다시 실행합니다.

## ROSA Fixture 검증

Fixture 릴리스는 v2 Release를 사용해 `release-fixture` 브랜치에 반영합니다. `release-state.yaml`의 `fixture: true`와 Frontend·Backend 모두의 `-fixture` 패키지명이 일치해야 합니다. 기본 검증과 `main` 배포는 Fixture를 거부합니다. `--allow-fixture`를 사용해도 상태 파일과 패키지명이 어긋나면 실패합니다.

1. `release-fixture`의 변경을 `scripts/validate.sh --strict --allow-fixture`로 검증합니다. 승인 후 Argo CD Application에 `argocd/application-fixture.patch.yaml`을 적용합니다. 패치는 `targetRevision`만 변경하며 평상시에는 적용하지 않습니다.
2. Argo CD의 대상 리비전이 `release-fixture`인지 확인한 뒤 승인된 절차로 Sync하고 Pod의 Fixture 이미지와 서비스 상태를 확인합니다.
3. 검증이 끝나면 성공 여부와 관계없이 Application의 `targetRevision`을 반드시 `main`으로 되돌립니다. `argocd app get <이름> -o json`의 `spec.source.targetRevision`이 `main`인지 확인합니다. `main` 리비전을 동기화하고 실제 배포 이미지와 서비스 상태를 확인합니다.
