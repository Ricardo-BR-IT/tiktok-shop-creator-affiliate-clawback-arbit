import pytest
import json
import hmac
import hashlib
from handler import execute_action, handle_webhook

@pytest.fixture
def base_payload():
    return {
        "order_id": "TT-998877665544",
        "affiliate_id": "creator_88291",
        "gross_commission_amount": 45.5,
        "shipping_subsidy_cost": 12.2,
        "return_status": "completed",
        "is_clawback_eligible": True,
        "crono_coins_balance": 1500
    }

def test_reconcile_affiliate_payouts_logic(base_payload):
    """Test 1: Verify exact numeric and dict invariants for reconciliation."""
    result = execute_action("reconcile_affiliate_payouts", base_payload, {})
    
    assert result["clawback_applied"] == 45.5
    assert result["status"] == "reconciled"
    assert "reconciliation_id" in result
    assert len(result["reconciliation_id"]) == 32  # MD5 hex length

def test_execute_action_edge_cases():
    """Test 2: Verify secondary actions and B2B edge cases."""
    # Margin calculation edge case: High subsidy
    margin_payload = {"gross_commission_amount": 100.0, "shipping_subsidy_cost": 90.0}
    margin_res = execute_action("calculate_net_margin_post_return", margin_payload, {})
    assert margin_res["margin_health"] == "critical"
    assert margin_res["net_margin"] < 20.0
    
    # Risk cohort analysis
    risk_res = execute_action("flag_high_risk_affiliate_cohorts", {}, {})
    assert risk_res["risk_score"] == 0.85
    assert risk_res["action"] == "hold_payout"
    
    # Unknown action
    unknown = execute_action("invalid_action", {}, {})
    assert "error" in unknown

def test_handle_webhook_flow(base_payload):
    """Test 3: Verify webhook handling with signature validation."""
    secret = "super-secret-key"
    msg = json.dumps(base_payload, sort_keys=True).encode()
    signature = hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
    
    ctx = {"webhook_secret": secret, "signature": signature}
    result = handle_webhook("order.returned", base_payload, ctx)
    
    assert result["handled"] is True
    assert result["event_type"] == "order.returned"
    assert result["data"]["clawback_applied"] == 45.5

def test_boundary_and_invalid_values():
    """Test 4: Resilience against zero, negative, and invalid inputs."""
    # Zero values
    zero_payload = {"gross_commission_amount": 0, "shipping_subsidy_cost": 0}
    res = execute_action("calculate_net_margin_post_return", zero_payload, {})
    assert res["net_margin"] == 0.0
    
    # Invalid payload type
    with pytest.raises(ValueError):
        execute_action("reconcile_affiliate_payouts", "not_a_dict", {})
        
    # Invalid signature
    bad_ctx = {"webhook_secret": "secret", "signature": "wrong_sig"}
    res_bad = handle_webhook("order.created", {}, bad_ctx)
    assert res_bad["handled"] is False
    assert res_bad["reason"] == "invalid_signature"

def test_reconciliation_no_action():
    """Verify logic when clawback is not eligible."""
    payload = {"order_id": "123", "is_clawback_eligible": False, "return_status": "completed"}
    res = execute_action("reconcile_affiliate_payouts", payload, {})
    assert res["clawback_applied"] == 0.0
    assert res["status"] == "verified_no_action"