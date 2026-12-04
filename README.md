# ReleaseGuard GitOps

ReleaseGuard의 ROSA 배포 매니페스트와 Argo CD 설정을 관리합니다. `release-guard-v2`의 Release 워크플로가 이미지 Digest와 설정을 갱신하면 Argo CD가 `main`의 `deploy/rosa`를 동기화합니다.

- [배포 구성과 검증 절차](docs/deploy.md)
- [Secret 이름과 키](docs/secrets.md)
- [GitOps 롤백 절차](docs/rollback.md)
