# SSAFY 수업 코드와 웹 변경 대조

다운로드 원본에서 `11_Class_Code.zip`과 `12_Class_Practice_Lite.zip`의 Django REST와 Vue 과제를 열어 표본을 확인했다. 공식 PDF, AI 소개자료, 기획서, ERD SQL, 데이터·팀·법령 가이드 및 V5.1 내부 문서를 기준으로 서비스 계약 우선순위를 확인했다.

| 확인한 표본 | 현재 코드와 이번 변경 |
|---|---|
| 11 수업의 `09_django_rest_framework`, `10_django_rest_framework_2`의 articles views·serializers | 함수형 `@api_view`, ORM queryset, 명시적 Serializer, `Response`, `urlpatterns`와 `path()`를 유지했다. 계정에 수정 필드 허용 목록을 두고 아이디·권한 설정을 기존 소속 경로에서 처리한다. |
| 12 실습의 `django_ws_11_b`, `django_ws_11_c`의 todos CRUD | Serializer 검증 후 저장과 상태 코드 흐름을 따랐다. CSV 확정 및 비밀번호 변경에는 트랜잭션을 사용한다. 복수 변경의 원자성과 계정·관리자 소속의 일관성이 필요하다. |
| 11 수업의 `06_Vue_Router`, `07_State_Management`, `08_Vue_with_DRF`, 12 실습의 `vue_ex_8_1` | Vue SFC `script setup`, `ref`, `computed`, `onMounted`, `v-model`, `v-if`, `v-for`와 Axios를 유지했다. 업무 데이터는 화면이 관리하고 공용 Pinia에는 계정과 사업장 상태를 둔다. |

세션·CSRF, 사업장 revision, 데이터 잠금, 외부 응답 검증 및 명시적 오류 처리는 실서비스 요구를 따라 유지했다. 클래스·라우팅 체계와 26개 업무 테이블 구조는 기존 프로젝트에 따른다.
