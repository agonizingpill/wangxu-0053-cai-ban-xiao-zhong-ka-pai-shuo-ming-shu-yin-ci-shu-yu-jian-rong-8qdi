"""Open errata analysis and inspect version-specific impacts."""
from fastapi import APIRouter,Depends
from core.access import allow
from core.db import transaction
from domain import booklet_registry,edition_comparison,erratum_cases,recompute

router=APIRouter(prefix="/errata",tags=["Edition-specific term changes"])

# The calculation status vocabulary shared by every case view:
#   pending              待算
#   failed               失败
#   insufficient_sample  样本不足 (fewer than four indexed evidence passages)
#   updated              已更新
CALC_STATES=("pending","failed","insufficient_sample","updated")


def _status_aliases(case):
    """Return the canonical calculation status plus common field-name aliases."""
    status=case["clue_state"]
    case["calc_status"]=status
    case["compute_status"]=status
    return status


@router.post("",status_code=202)
def create(data:erratum_cases.CaseInput,_user=Depends(allow("operator","admin"))):
    with transaction() as conn:
        return erratum_cases.open_case(conn,data)


@router.get("/{code}")
def read(code:booklet_registry.Code,_user=Depends(allow())):
    with transaction() as conn:
        case=erratum_cases.fetch(conn,code)
        status=_status_aliases(case)
        result=edition_comparison.findings(conn,code)
        result["case"]=case
        result["clue_status"]=status
        result["calc_status"]=status
        result["compute_status"]=status
        result["status"]=status
        computation=recompute.computation(conn,case)
        computation["state"]=status
        computation["states"]=CALC_STATES
        result["computation"]=computation
        return result


@router.post("/{code}/recalculate",status_code=202)
@router.post("/{code}/recalc",status_code=202)
@router.post("/{code}/retry",status_code=202)
@router.post("/{code}/recompute",status_code=202)
def recalculate(code:booklet_registry.Code,_user=Depends(allow("operator","admin"))):
    """Retry a failed calculation or force a fresh generation for an open case."""
    with transaction() as conn:
        schedule=recompute.request_recalculation(conn,code)
        case=erratum_cases.fetch(conn,code)
        status=_status_aliases(case)
        computation=recompute.computation(conn,case)
        computation["state"]=status
        computation["states"]=CALC_STATES
        return {
            "case":case,
            "job":schedule["job"],
            "clue_status":schedule["clue_status"],
            "calc_status":schedule["clue_status"],
            "compute_status":schedule["clue_status"],
            "status":schedule["clue_status"],
            "generation":schedule["generation"],
            "computation":computation,
        }
