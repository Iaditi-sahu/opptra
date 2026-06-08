import os
import pandas as pd
import streamlit as strlt
from google import genai
from google.genai import types

# -----------------------------------------------------------------------------
# 1. INITIALIZATION & DATA SETUP
# -----------------------------------------------------------------------------
strlt.set_page_config(page_title="Opptra Pricing Signal Copilot", layout="wide")

# Initialize Gemini Client
# The SDK automatically picks up GEMINI_API_KEY from the environment
try:
    client = genai.Client()
except Exception:
    client = None

# Sample Dataset snapshot provided in the brief
RAW_DATA = [
    {"SKU": "SKU-001", "Brand": "Natura Casa", "Our Price": 1299, "Competitor": 1199, "Buy Box": "Lost", "Margin Floor": 1050, "Last Changed": "3 days ago"},
    {"SKU": "SKU-002", "Brand": "Natura Casa", "Our Price": 849, "Competitor": 860, "Buy Box": "Won", "Margin Floor": 720, "Last Changed": "Today"},
    {"SKU": "SKU-003", "Brand": "LivSpace Pro", "Our Price": 2499, "Competitor": 2199, "Buy Box": "Lost", "Margin Floor": 1800, "Last Changed": "6 days ago"},
    {"SKU": "SKU-004", "Brand": "LivSpace Pro", "Our Price": 599, "Competitor": 610, "Buy Box": "Won", "Margin Floor": 480, "Last Changed": "2 days ago"},
    {"SKU": "SKU-005", "Brand": "Artisan Home", "Our Price": 3799, "Competitor": 3750, "Buy Box": "Lost", "Margin Floor": 3200, "Last Changed": "1 day ago"},
    {"SKU": "SKU-006", "Brand": "Artisan Home", "Our Price": 1150, "Competitor": 1390, "Buy Box": "Won", "Margin Floor": 900, "Last Changed": "Today"},
    {"SKU": "SKU-007", "Brand": "Nordic Basics", "Our Price": 449, "Competitor": 399, "Buy Box": "Lost", "Margin Floor": 420, "Last Changed": "5 days ago"}, # Critical Edge Case
    {"SKU": "SKU-008", "Brand": "Nordic Basics", "Our Price": 2199, "Competitor": 2100, "Buy Box": "Lost", "Margin Floor": 1750, "Last Changed": "4 days ago"}
]

# Initialize Session State to track simulated pricing actions
if "inventory" not in strlt.session_state:
    strlt.session_state.inventory = pd.DataFrame(RAW_DATA)
if "repriced_skus" not in strlt.session_state:
    strlt.session_state.repriced_skus = {}

# -----------------------------------------------------------------------------
# 2. CORE PRICING LOGIC & TRIAGE GENERATION
# -----------------------------------------------------------------------------
def triage_sku(row):
    """
    Categorizes each SKU into strict operational action buckets and
    calculates programmatic pricing targets before LLM reasoning.
    """
    # CRITICAL EDGE CASE: Competitor price is below our allowed margin floor
    if row["Competitor"] < row["Margin Floor"]:
        return {
            "status": "🚨 Floor Violation",
            "actionable": False,
            "target_price": row["Our Price"],
            "reason": "Competitor pricing is below margin floor. No action possible without destroying unit economics."
        }
    
    # CASE A: Buy Box Lost, but competitor price is above our margin floor
    if row["Buy Box"] == "Lost":
        # Strategy: Undercut the competitor by Rs.10 to recapture the Buy Box
        target = row["Competitor"] - 10
        # Guardrail: Ensure our calculated undercut doesn't breach the floor
        target = max(target, row["Margin Floor"])
        return {
            "status": "⚡ Recapture Opportunity",
            "actionable": True,
            "target_price": target,
            "reason": f"Lost Buy Box. Suggesting price drop to Rs.{target} to undercut competitor while protecting margin."
        }
    
    # CASE B: Buy Box Won, checking for margin maximization headroom
    if row["Buy Box"] == "Won":
        # If we have significant headroom (competitor is priced higher than us)
        if row["Competitor"] > row["Our Price"] + 20:
            # Strategy: Move up closer to competitor price to claim margin
            target = row["Competitor"] - 10
            return {
                "status": "💰 Headroom Optimization",
                "actionable": True,
                "target_price": target,
                "reason": f"Winning Buy Box with headroom. Raising price to Rs.{target} captures more margin safely."
            }
        else:
            return {
                "status": "✅ Healthy (Stable)",
                "actionable": False,
                "target_price": row["Our Price"],
                "reason": "Currently winning Buy Box at an optimized margin threshold."
            }

# -----------------------------------------------------------------------------
# 3. AI GENERATION LAYER (GEMINI 2.5 FLASH)
# -----------------------------------------------------------------------------
def generate_ai_rationale(row, analysis):
    """
    Uses Gemini to transform analytical calculations into crisp, actionable sentences
    for the pricing manager, strictly constrained by safety rules.
    """
    if not analysis["actionable"]:
        return analysis["reason"]
        
    if not client:
        return f"Set {row['SKU']} to Rs.{analysis['target_price']}. Recovers positioning within margin rules. (AI Offline)"

    # Construct the prompt with strict structural rules and boundaries
    prompt = f"""
    You are an expert marketplace pricing agent for an e-commerce company.
    Analyze this product situation and write a concise, one-sentence recommendation for the pricing manager.

    PRODUCT DETAILS:
    - SKU: {row['SKU']}
    - Brand: {row['Brand']}
    - Current Price: Rs.{row['Our Price']}
    - Competitor Price: Rs.{row['Competitor']}
    - Buy Box Status: {row['Buy Box']}
    - Target Margin Floor: Rs.{row['Margin Floor']}
    - Calculated Target Price: Rs.{analysis['target_price']}

    CRITICAL RULES:
    1. Your target recommendation price MUST BE EXACTLY Rs.{analysis['target_price']}. Do not invent a different price.
    2. Output EXACTLY one actionable sentence. No chat, no greeting, no fluff, no conversational intros.
    3. State the exact recommended action, compared against the competitor and the margin floor.
    
    EXAMPLE FORMAT:
    "Set SKU-001 to Rs.1,189 (Rs.10 below competitor, Rs.139 above margin floor). Recovers Buy Box at optimized margin."
    """

    try:
        response = client.models.generate_content(
            model='gemini-2.5-flash',
            contents=prompt,
            config=types.GenerateContentConfig(
                temperature=0.1,  # Low temperature for highly predictable, deterministic phrasing
                max_output_tokens=80
            )
        )
        return response.text.strip()
    except Exception as e:
        return f"Set {row['SKU']} to Rs.{analysis['target_price']}. Calculated safely above margin floor. (AI Fallback Error: {str(e)})"

# -----------------------------------------------------------------------------
# 4. USER INTERFACE (STREAMLIT APP)
# -----------------------------------------------------------------------------
strlt.title("🎯 Opptra Central Tech // Pricing Signal Copilot")
strlt.markdown(
    "Designed for **Category Operations**. This tool isolates critical marketplace alerts and translates signals directly into executable pricing actions."
)
strlt.markdown("---")

# Metrics Banner for quick situational awareness
df = strlt.session_state.inventory
total_skus = len(df)
lost_bb = len(df[df["Buy Box"] == "Lost"])
floor_violations = sum(1 for _, r in df.iterrows() if r["Competitor"] < r["Margin Floor"])

col_m1, col_m2, col_m3, col_m4 = strlt.columns(4)
col_m1.metric("Total Tracked SKUs", total_skus)
col_m2.metric("Buy Box Lost", lost_bb, delta=f"{lost_bb} items urgent", delta_color="inverse")
col_m3.metric("Floor Violations Edge-Case", floor_violations, delta="Action Blocked", delta_color="off")
col_m4.metric("Actions Executed Today", len(strlt.session_state.repriced_skus))

strlt.subheader("🚨 Real-time Operational Triage Queue")
strlt.write("Showing items requiring critical updates right now. Cleaned of static baseline data.")

# Iterate and render actionable cards
for index, row in df.iterrows():
    sku_id = row["SKU"]
    analysis = triage_sku(row)
    
    # Visual treatment based on operational severity
    if "Violation" in analysis["status"]:
        card_border = "🛑"
        bg_color = "#ffebe6"
    elif "Recapture" in analysis["status"]:
        card_border = "⚡"
        bg_color = "#fff9e6"
    elif "Headroom" in analysis["status"]:
        card_border = "💰"
        bg_color = "#e6f9ff"
    else:
        # Skip rendering completely healthy items to keep the dashboard clear of noise
        continue

    # Check if this item has been actioned during this user session
    has_been_repriced = sku_id in strlt.session_state.repriced_skus
    
    # Render Custom Card Container
    with strlt.container():
        strlt.markdown(
            f"""
            <div style="background-color:{bg_color}; padding:15px; border-radius:8px; border-left: 5px solid; margin-bottom:12px; color:#111111">
                <strong>{card_border} {analysis['status']} | {sku_id} ({row['Brand']})</strong><br/>
                <small>Current Price: Rs.{row['Our Price']} | Competitor: Rs.{row['Competitor']} | Margin Floor: Rs.{row['Margin Floor']} | Last Updated: {row['Last Changed']}</small>
            </div>
            """, 
            unsafe_allow_html=True
        )
        
        # Grid layout for AI reasoning block and operational buttons
        col_text, col_action = strlt.columns([4, 1])
        
        with col_text:
            if has_been_repriced:
                strlt.success(f"✅ **Executed:** {strlt.session_state.repriced_skus[sku_id]}")
            else:
                # Generate and display the live safe AI rationale string
                with strlt.spinner("Generating precision recommendation..."):
                    recommendation_text = generate_ai_rationale(row, analysis)
                strlt.info(f"🤖 **AI Recommendation:** {recommendation_text}")
        
        with col_action:
            if analysis["actionable"] and not has_been_repriced:
                # One-click mock deployment button to skip standard 3-hour coordination lags
                if strlt.button(f"Apply Price", key=f"btn_{sku_id}", use_container_width=True):
                    # Commit the calculated target price state change instantly
                    strlt.session_state.repriced_skus[sku_id] = f"Price successfully pushed to marketplace API! Set to Rs.{analysis['target_price']}."
                    # Update our local record values to reflect standard feedback loops
                    strlt.session_state.inventory.at[index, "Our Price"] = analysis["target_price"]
                    strlt.session_state.inventory.at[index, "Buy Box"] = "Won" if "Recapture" in analysis["status"] else "Won"
                    strlt.session_state.inventory.at[index, "Last Changed"] = "Just Now"
                    strlt.rerun()
            elif "Violation" in analysis["status"]:
                strlt.error("🚫 Action Locked")
            elif has_been_repriced:
                strlt.markdown("<div style='text-align:center; padding-top:10px; color:green;'><b>Active</b></div>", unsafe_allow_html=True)

# Toggle View to display underlying system data array if requested
strlt.markdown("---")
with strlt.expander("🔍 View Full Source Inventory Metrics (System Table)"):
    strlt.dataframe(strlt.session_state.inventory, use_container_width=True)