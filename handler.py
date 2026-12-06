import json
import hashlib
import hmac
import re
from decimal import Decimal, ROUND_HALF_UP
from datetime import datetime
from statistics import mean

def _to_dec(val: any) -> Decimal:
    return Decimal(str(val)).quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)

def _verify_hmac(payload: dict, signature: str, secret: str) -> bool:
    """Verifies TikTok Shop webhook HMAC signature."""
    msg = json.dumps(payload, sort_keys=True).encode()
    expected = hmac.new(secret.encode(), msg, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, signature)

def calculate_net_margin(gross: float, subsidy: float, commission: float, return_rate: float = 0.15) -> dict:
    """Calculates margin erosion considering return risk and shipping leakage."""
    g, s, c = _to_dec(gross), _to_dec(subsidy), _to_dec(commission)
    rr = Decimal(str(return_rate))
    
    # Margin = Gross - (Commission * (1 - rr)) - (Subsidy * (1 + rr))
    net_payout = c * (Decimal("1") - rr)
    leakage = s * (Decimal("1") + rr)
    net_margin = g - net_payout - leakage
    
    return {
        "net_margin": float(net_margin),
        "payout_exposure": float(net_payout),
        "shipping_leakage_risk": float(leakage),
        "margin_health": "healthy" if net_margin > (g * Decimal("0.2")) else "critical"
    }

def reconcile_affiliate_payouts(payload: dict) -> dict:
    """Reconciles clawback eligibility against order status."""
    is_eligible = payload.get("is_clawback_eligible", False)
    status = payload.get("return_status")
    gross_comm = _to_dec(payload.get("gross_commission_amount", 0))
    
    clawback_amount = gross_comm if (is_eligible and status == "completed") else Decimal("0.00")
    
    return {
        "reconciliation_id": hashlib.md5(f"{payload.get('order_id')}".encode()).hexdigest(),
        "clawback_applied": float(clawback_amount),
        "status": "reconciled" if clawback_amount > 0 else "verified_no_action",
        "timestamp": datetime.utcnow().isoformat()
    }

def execute_action(action: str, payload: dict, tenant_ctx: dict) -> dict:
    """Main entry point for FinOps arbitrage logic."""
    if not isinstance(payload, dict):
        raise ValueError("Invalid payload format")
    
    if action == "reconcile_affiliate_payouts":
        return reconcile_affiliate_payouts(payload)
    
    elif action == "calculate_net_margin_post_return":
        return calculate_net_margin(
            payload.get("gross_commission_amount", 0),
            payload.get("shipping_subsidy_cost", 0),
            payload.get("gross_commission_amount", 0)
        )
    
    elif action == "flag_high_risk_affiliate_cohorts":
        # Mock cohort analysis logic
        return {"risk_score": 0.85, "action": "hold_payout", "cohort": "high_return_rate_segment"}
    
    return {"error": "Unknown action", "action": action}

def handle_webhook(event_type: str, payload: dict, tenant_ctx: dict) -> dict:
    """Processes incoming TikTok Shop webhooks."""
    # Validate signature if secret exists in context
    secret = tenant_ctx.get("webhook_secret")
    if secret and not _verify_hmac(payload, tenant_ctx.get("signature", ""), secret):
        return {"handled": False, "reason": "invalid_signature"}
    
    result = {}
    if event_type in ["order.created", "order.paid"]:
        result = execute_action("calculate_net_margin_post_return", payload, tenant_ctx)
    elif event_type == "order.returned":
        result = execute_action("reconcile_affiliate_payouts", payload, tenant_ctx)
    
    return {
        "handled": True,
        "event_type": event_type,
        "processed_at": datetime.utcnow().isoformat(),
        "data": result
    }

# Optional: Integration helper for live TikTok API
def get_tiktok_client(access_token: str):
    """Factory for authenticated TikTok API calls."""
    try:
        import httpx
        return httpx.Client(headers={"Authorization": f"Bearer {access_token}"})
    except ImportError:
        return None