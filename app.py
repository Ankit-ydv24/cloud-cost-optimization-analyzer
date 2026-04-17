"""Premium Streamlit UI for AWS Cloud Cost Optimizer."""

import os
import sys
import json

PROJECT_ROOT = os.path.dirname(os.path.abspath(__file__))
PACKAGE_ROOT = os.path.join(PROJECT_ROOT, "cloud_cost_analyzer")
if PACKAGE_ROOT not in sys.path:
    sys.path.insert(0, PACKAGE_ROOT)

import plotly.graph_objects as go
import streamlit as st

from cloud_cost_analyzer.calculators.cloudfront import calculate as calc_cloudfront
from cloud_cost_analyzer.calculators.ebs import calculate as calc_ebs
from cloud_cost_analyzer.calculators.ec2 import calculate as calc_ec2
from cloud_cost_analyzer.calculators.elb import calculate as calc_elb
from cloud_cost_analyzer.calculators.lambda_calc import calculate as calc_lambda
from cloud_cost_analyzer.calculators.rds import calculate as calc_rds
from cloud_cost_analyzer.calculators.s3 import calculate as calc_s3
from cloud_cost_analyzer.core.aggregator import CostAggregator
from cloud_cost_analyzer.core.aws_pricing_client import AWSPricingClient
from cloud_cost_analyzer.core.usage_schema import (
    CloudFrontUsage,
    EBSUsage,
    EC2Usage,
    ELBUsage,
    LambdaUsage,
    RDSUsage,
    S3Usage,
)
from cloud_cost_analyzer.optimizer.optimizer import CostOptimizer

st.set_page_config(
    page_title="CloudOptimizer - AWS Cost Analyzer",
    page_icon="☁️",
    layout="wide",
    initial_sidebar_state="expanded",
)

st.markdown(
    """
<style>
@import url('https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;700&display=swap');

html, body, [class*="css"] { font-family: 'Inter', sans-serif !important; }
.stApp { background: #0a0e1a !important; }
section[data-testid="stSidebar"] {
    background: #0f1422 !important;
    border-right: 1px solid #1e2a45 !important;
}
section[data-testid="stSidebar"] .stExpander {
    background: #111827 !important;
    border: 1px solid #1e2a45 !important;
    border-radius: 8px !important;
    margin-bottom: 6px !important;
}
section[data-testid="stSidebar"] label {
    color: #94a3b8 !important;
    font-size: 12px !important;
}
.stButton > button {
    background: linear-gradient(135deg, #2563eb, #1d4ed8) !important;
    color: white !important;
    border: none !important;
    border-radius: 8px !important;
    font-weight: 600 !important;
    font-size: 14px !important;
    padding: 12px 0 !important;
    width: 100% !important;
    transition: opacity .2s !important;
}
.stButton > button:hover { opacity: .88 !important; }

.metric-card {
    background: #0f1422;
    border: 1px solid #1e2a45;
    border-radius: 12px;
    padding: 20px 22px;
    position: relative;
    overflow: hidden;
}
.metric-card::before {
    content: '';
    position: absolute;
    top: 0; left: 0; right: 0;
    height: 2px;
}
.metric-card.blue::before { background: linear-gradient(90deg,#3b82f6,#6366f1); }
.metric-card.green::before { background: linear-gradient(90deg,#10b981,#34d399); }
.metric-card.amber::before { background: linear-gradient(90deg,#f59e0b,#fbbf24); }
.metric-label {
    font-size: 10px;
    font-weight: 600;
    color: #4a5a7a;
    text-transform: uppercase;
    letter-spacing: 1px;
    margin-bottom: 8px;
}
.metric-value {
    font-size: 30px;
    font-weight: 700;
    color: #f1f5f9;
    font-variant-numeric: tabular-nums;
}
.metric-sub { font-size: 12px; margin-top: 5px; }
.metric-sub.green { color: #34d399; }
.metric-sub.muted { color: #4a5a7a; }

.section-card {
    background: #0f1422;
    border: 1px solid #1e2a45;
    border-radius: 12px;
    padding: 18px 20px;
    margin-bottom: 16px;
}
.section-title {
    font-size: 13px;
    font-weight: 600;
    color: #94a3b8;
    display: flex;
    align-items: center;
    gap: 8px;
    margin-bottom: 14px;
}
.section-title-dot {
    width: 6px; height: 6px;
    border-radius: 50%;
    background: #3b82f6;
    display: inline-block;
}

div[data-testid="stDataFrame"] { border-radius: 8px !important; overflow: hidden !important; }
div[data-testid="stDataFrame"] table { background: #0f1422 !important; }
div[data-testid="stDataFrame"] th {
    background: #111827 !important;
    color: #4a5a7a !important;
    font-size: 10px !important;
    font-weight: 600 !important;
    text-transform: uppercase !important;
    letter-spacing: .8px !important;
}
div[data-testid="stDataFrame"] td { color: #94a3b8 !important; font-size: 13px !important; }

h1, h2, h3 { color: #f1f5f9 !important; }
p, .stMarkdown p { color: #94a3b8 !important; }
.stSelectbox > div, .stNumberInput > div, .stSlider { color: #94a3b8 !important; }
.stSlider > div > div > div > div { background: #3b82f6 !important; }
</style>
""",
    unsafe_allow_html=True,
)

_usage_candidates = [
    os.path.join(PROJECT_ROOT, "sample_usage.json"),
    os.path.join(PACKAGE_ROOT, "sample_usage.json"),
]
defaults = None
for _usage_path in _usage_candidates:
    if os.path.exists(_usage_path):
        with open(_usage_path) as f:
            defaults = json.load(f)
        break

if defaults is None:
    st.error("sample_usage.json not found. Place it in project root or cloud_cost_analyzer/.")
    st.stop()

st.sidebar.markdown(
    """
<div style="display:flex;align-items:center;gap:10px;padding:8px 0 16px;border-bottom:1px solid #1e2a45;margin-bottom:16px">
  <div style="width:32px;height:32px;background:linear-gradient(135deg,#2563eb,#6366f1);border-radius:8px;display:flex;align-items:center;justify-content:center;font-size:16px">☁</div>
  <div>
    <div style="font-size:14px;font-weight:700;color:#e2e8f0">CloudOptimizer</div>
    <div style="font-size:11px;color:#4a5a7a">AWS Cost Analyzer</div>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

st.sidebar.markdown(
    '<div style="font-size:10px;font-weight:600;color:#3d4f6e;letter-spacing:1.2px;text-transform:uppercase;margin-bottom:8px">Configure Services</div>',
    unsafe_allow_html=True,
)

with st.sidebar.expander("⚡ EC2", expanded=False):
    ec2_defaults = defaults["EC2"]
    ec2_instance_options = ["t3.micro", "t3.small", "t3.medium", "t3.large", "m5.large", "m5.xlarge"]
    ec2_instance_type = st.selectbox(
        "Instance Type",
        ec2_instance_options,
        index=ec2_instance_options.index(ec2_defaults["instance_type"]),
        key="ec2_instance_type",
    )
    st.divider()
    ec2_hours = st.slider(
        "Hours per Month",
        min_value=0,
        max_value=744,
        value=int(ec2_defaults["hours_per_month"]),
        key="ec2_hours_per_month",
    )
    st.divider()
    ec2_os = st.radio(
        "OS",
        ["Linux", "Windows"],
        index=0 if ec2_defaults["os"] == "Linux" else 1,
        key="ec2_os",
    )
    st.divider()
    ec2_pricing_model = st.selectbox(
        "Pricing Model",
        ["ON_DEMAND", "RESERVED_1YR", "SPOT"],
        index=["ON_DEMAND", "RESERVED_1YR", "SPOT"].index(ec2_defaults["pricing_model"]),
        key="ec2_pricing_model",
    )

with st.sidebar.expander("💾 EBS", expanded=False):
    ebs_defaults = defaults["EBS"]
    ebs_volume_type_options = ["gp2", "gp3", "io1", "io2", "st1", "sc1"]
    ebs_volume_type = st.selectbox(
        "Volume Type",
        ebs_volume_type_options,
        index=ebs_volume_type_options.index(ebs_defaults["volume_type"]),
        key="ebs_volume_type",
    )
    st.divider()
    ebs_size_gb = st.number_input(
        "Size (GB)",
        min_value=1,
        max_value=16000,
        value=int(ebs_defaults["size_gb"]),
        key="ebs_size_gb",
    )
    ebs_iops = st.number_input(
        "IOPS",
        min_value=100,
        max_value=64000,
        value=int(ebs_defaults["iops"]),
        key="ebs_iops",
    )
    ebs_throughput = st.number_input(
        "Throughput (MB/s)",
        min_value=0,
        max_value=1000,
        value=int(ebs_defaults["throughput_mbps"]),
        key="ebs_throughput_mbps",
    )

with st.sidebar.expander("🗄️ S3", expanded=False):
    s3_defaults = defaults["S3"]
    s3_storage_gb = st.number_input(
        "Storage (GB)",
        min_value=0,
        value=int(s3_defaults["storage_gb"]),
        key="s3_storage_gb",
    )
    st.divider()
    s3_storage_class_options = ["STANDARD", "STANDARD_IA", "GLACIER", "INTELLIGENT_TIERING"]
    s3_storage_class = st.selectbox(
        "Storage Class",
        s3_storage_class_options,
        index=s3_storage_class_options.index(s3_defaults["storage_class"]),
        key="s3_storage_class",
    )
    st.divider()
    s3_put_requests = st.number_input(
        "PUT Requests",
        min_value=0,
        value=int(s3_defaults["put_requests"]),
        key="s3_put_requests",
    )
    s3_get_requests = st.number_input(
        "GET Requests",
        min_value=0,
        value=int(s3_defaults["get_requests"]),
        key="s3_get_requests",
    )
    s3_data_transfer = st.number_input(
        "Data Transfer (GB)",
        min_value=0,
        value=int(s3_defaults["data_transfer_gb"]),
        key="s3_data_transfer_gb",
    )

with st.sidebar.expander("λ Lambda", expanded=False):
    lambda_defaults = defaults["LAMBDA"]
    lambda_requests = st.number_input(
        "Requests per Month",
        min_value=0,
        value=int(lambda_defaults["requests_per_month"]),
        key="lambda_requests_per_month",
    )
    st.divider()
    lambda_avg_duration = st.number_input(
        "Avg Duration (ms)",
        min_value=1,
        max_value=900000,
        value=int(lambda_defaults["avg_duration_ms"]),
        key="lambda_avg_duration_ms",
    )
    lambda_memory = st.selectbox(
        "Memory (MB)",
        [128, 256, 512, 1024, 2048, 3008],
        index=[128, 256, 512, 1024, 2048, 3008].index(int(lambda_defaults["memory_mb"])),
        key="lambda_memory_mb",
    )

with st.sidebar.expander("🗃️ RDS", expanded=False):
    rds_defaults = defaults["RDS"]
    rds_instance_type_options = ["db.t3.micro", "db.t3.small", "db.t3.medium", "db.m5.large"]
    rds_instance_type = st.selectbox(
        "Instance Type",
        rds_instance_type_options,
        index=rds_instance_type_options.index(rds_defaults["instance_type"]),
        key="rds_instance_type",
    )
    st.divider()
    rds_engine_options = ["MySQL", "PostgreSQL", "MariaDB", "Oracle", "SQL Server"]
    rds_engine = st.selectbox(
        "Engine",
        rds_engine_options,
        index=rds_engine_options.index(rds_defaults["engine"]),
        key="rds_engine",
    )
    st.divider()
    rds_storage_gb = st.number_input(
        "Storage (GB)",
        min_value=20,
        value=int(rds_defaults["storage_gb"]),
        key="rds_storage_gb",
    )
    rds_multi_az = st.toggle(
        "Enable Multi-AZ",
        value=bool(rds_defaults["multi_az"]),
        key="rds_multi_az",
    )

with st.sidebar.expander("⚖️ ELB", expanded=False):
    elb_defaults = defaults["ELB"]
    elb_lb_type_options = ["ALB", "NLB", "CLB"]
    elb_lb_type = st.selectbox(
        "Load Balancer Type",
        elb_lb_type_options,
        index=elb_lb_type_options.index(elb_defaults["lb_type"]),
        key="elb_lb_type",
    )
    st.divider()
    elb_hours = st.slider(
        "Hours per Month",
        min_value=0,
        max_value=744,
        value=int(elb_defaults["hours_per_month"]),
        key="elb_hours_per_month",
    )
    st.divider()
    elb_lcu_per_hour = st.number_input(
        "LCU per Hour",
        min_value=0.0,
        value=float(elb_defaults["lcu_per_hour"]),
        key="elb_lcu_per_hour",
    )

with st.sidebar.expander("🌐 CloudFront", expanded=False):
    cf_defaults = defaults["CLOUDFRONT"]
    cf_data_transfer = st.number_input(
        "Data Transfer (GB)",
        min_value=0,
        value=int(cf_defaults["data_transfer_gb"]),
        key="cf_data_transfer_gb",
    )
    st.divider()
    cf_requests = st.number_input(
        "Requests",
        min_value=0,
        value=int(cf_defaults["requests"]),
        key="cf_requests",
    )

st.markdown(
    """
<div style="display:flex;align-items:flex-start;justify-content:space-between;margin-bottom:24px">
  <div>
    <h1 style="font-size:22px;font-weight:700;margin:0;color:#f1f5f9">Cost Dashboard
      <span style="background:#1e3a5f;color:#60a5fa;font-size:11px;padding:3px 10px;border-radius:20px;font-weight:600;margin-left:10px;vertical-align:middle">AWS · us-east-1</span>
    </h1>
    <p style="font-size:12px;color:#4a5a7a;margin-top:4px">Real-time cost analysis and optimization recommendations</p>
  </div>
</div>
""",
    unsafe_allow_html=True,
)

col_btn = st.columns([1, 2, 1])[1]
with col_btn:
    calculate = st.button("⟳  Calculate Costs", use_container_width=True)

if calculate:
    try:
        ec2_usage = EC2Usage(
            instance_type=ec2_instance_type,
            region=ec2_defaults["region"],
            hours_per_month=float(ec2_hours),
            os=ec2_os,
            pricing_model=ec2_pricing_model,
        )
        ebs_usage = EBSUsage(
            volume_type=ebs_volume_type,
            size_gb=float(ebs_size_gb),
            region=ebs_defaults["region"],
            iops=int(ebs_iops),
            throughput_mbps=int(ebs_throughput),
        )
        s3_usage = S3Usage(
            storage_gb=float(s3_storage_gb),
            region=s3_defaults["region"],
            put_requests=int(s3_put_requests),
            get_requests=int(s3_get_requests),
            data_transfer_gb=float(s3_data_transfer),
            storage_class=s3_storage_class,
        )
        lambda_usage = LambdaUsage(
            requests_per_month=int(lambda_requests),
            avg_duration_ms=float(lambda_avg_duration),
            memory_mb=int(lambda_memory),
            region=lambda_defaults["region"],
        )
        rds_usage = RDSUsage(
            instance_type=rds_instance_type,
            engine=rds_engine,
            storage_gb=float(rds_storage_gb),
            region=rds_defaults["region"],
            multi_az=bool(rds_multi_az),
        )
        elb_usage = ELBUsage(
            lb_type=elb_lb_type,
            hours_per_month=float(elb_hours),
            region=elb_defaults["region"],
            lcu_per_hour=float(elb_lcu_per_hour),
        )
        cloudfront_usage = CloudFrontUsage(
            data_transfer_gb=float(cf_data_transfer),
            requests=int(cf_requests),
            region=cf_defaults["region"],
        )

        usage_objects = [
            ec2_usage,
            ebs_usage,
            s3_usage,
            lambda_usage,
            rds_usage,
            elb_usage,
            cloudfront_usage,
        ]

        st.session_state["base_usages"] = {
            "EC2": ec2_usage,
            "EBS": ebs_usage,
            "S3": s3_usage,
            "LAMBDA": lambda_usage,
            "RDS": rds_usage,
            "ELB": elb_usage,
            "CLOUDFRONT": cloudfront_usage,
        }

        for usage in usage_objects:
            usage.validate()
    except ValueError as e:
        st.error(str(e))
    else:
        client = AWSPricingClient()

        service_costs = [
            calc_ec2(ec2_usage, client),
            calc_ebs(ebs_usage, client),
            calc_s3(s3_usage, client),
            calc_lambda(lambda_usage, client),
            calc_rds(rds_usage, client),
            calc_elb(elb_usage, client),
            calc_cloudfront(cloudfront_usage, client),
        ]

        aggregator = CostAggregator()
        for cost in service_costs:
            aggregator.add_service_cost(cost)

        report_dict = aggregator.to_report_dict()

        optimizer = CostOptimizer()
        recommendations = optimizer.analyze(report_dict)
        total_savings = optimizer.total_possible_savings(recommendations)

        st.session_state["report_dict"] = report_dict
        st.session_state["recommendations"] = recommendations
        st.session_state["total_savings"] = total_savings

if "report_dict" in st.session_state:
    rd = st.session_state["report_dict"]
    recs = st.session_state["recommendations"]
    total_savings = st.session_state["total_savings"]

    c1, c2, c3 = st.columns(3)
    with c1:
        st.markdown(
            f"""<div class="metric-card blue">
          <div class="metric-label">Monthly Cost</div>
          <div class="metric-value">${rd['total_monthly_cost']:,.2f}</div>
          <div class="metric-sub muted">{rd['service_count']} active services</div>
        </div>""",
            unsafe_allow_html=True,
        )
    with c2:
        st.markdown(
            f"""<div class="metric-card green">
          <div class="metric-label">Annual Projection</div>
          <div class="metric-value">${rd['total_annual_cost']:,.2f}</div>
          <div class="metric-sub green">↑ Based on current usage</div>
        </div>""",
            unsafe_allow_html=True,
        )
    with c3:
        pct = round((total_savings / rd["total_monthly_cost"] * 100) if rd["total_monthly_cost"] > 0 else 0)
        st.markdown(
            f"""<div class="metric-card amber">
          <div class="metric-label">Potential Savings</div>
          <div class="metric-value">${total_savings:,.2f}</div>
          <div class="metric-sub green">↓ {pct}% reducible per month</div>
        </div>""",
            unsafe_allow_html=True,
        )

    st.markdown('<div style="margin-top:16px"></div>', unsafe_allow_html=True)

    ch1, ch2 = st.columns(2)

    with ch1:
        st.markdown(
            '<div class="section-card"><div class="section-title"><span class="section-title-dot"></span>Cost Breakdown by Service</div>',
            unsafe_allow_html=True,
        )
        costs = rd["services"]
        fig_pie = go.Figure(
            go.Pie(
                labels=list(costs.keys()),
                values=[v["monthly_cost"] for v in costs.values()],
                hole=0.62,
                textinfo="percent",
                textfont=dict(size=12, color="#94a3b8"),
                marker=dict(
                    colors=["#f43f5e", "#10b981", "#22d3ee", "#3b82f6", "#fb923c", "#a78bfa", "#f59e0b"],
                    line=dict(width=0),
                ),
            )
        )
        fig_pie.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=10, b=10, l=10, r=10),
            height=260,
            font=dict(color="#94a3b8"),
            legend=dict(font=dict(size=12, color="#94a3b8"), bgcolor="rgba(0,0,0,0)", x=1, y=0.5),
        )
        st.plotly_chart(fig_pie, use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with ch2:
        st.markdown(
            '<div class="section-card"><div class="section-title"><span class="section-title-dot" style="background:#34d399"></span>Top Savings Opportunities</div>',
            unsafe_allow_html=True,
        )
        top_recs = recs[:8]
        if top_recs:
            fig_bar = go.Figure(
                go.Bar(
                    x=[r.monthly_savings for r in top_recs],
                    y=[f"{r.service}: {r.action[:35]}" for r in top_recs],
                    orientation="h",
                    marker=dict(
                        color=[r.monthly_savings for r in top_recs],
                        colorscale=[[0, "#1e3a5f"], [0.5, "#1d4ed8"], [1, "#3b82f6"]],
                        showscale=False,
                    ),
                    text=[f"${r.monthly_savings:.2f}" for r in top_recs],
                    textposition="outside",
                    textfont=dict(color="#94a3b8", size=11),
                )
            )
            fig_bar.update_layout(
                paper_bgcolor="rgba(0,0,0,0)",
                plot_bgcolor="rgba(0,0,0,0)",
                margin=dict(t=10, b=10, l=10, r=60),
                height=300,
                xaxis=dict(showgrid=True, gridcolor="#1e2a45", tickfont=dict(color="#4a5a7a"), zeroline=False),
                yaxis=dict(showgrid=False, tickfont=dict(color="#64748b", size=11)),
            )
            st.plotly_chart(fig_bar, use_container_width=True)
        else:
            st.markdown('<p style="color:#64748b">No recommendations available.</p>', unsafe_allow_html=True)
        st.markdown("</div>", unsafe_allow_html=True)

    st.markdown(
        '<div class="section-card"><div class="section-title"><span class="section-title-dot" style="background:#a78bfa"></span>Optimization Recommendations</div>',
        unsafe_allow_html=True,
    )

    def effort_badge(effort: str) -> str:
        colors = {
            "Low": ("#052e16", "#34d399"),
            "Medium": ("#431407", "#fb923c"),
            "High": ("#450a0a", "#f87171"),
        }
        bg, col = colors.get(effort, ("#111827", "#e2e8f0"))
        return (
            f'<span style="background:{bg};color:{col};padding:3px 10px;border-radius:20px;'
            f'font-size:11px;font-weight:600">{effort}</span>'
        )

    rows_html = ""
    for rec in recs:
        rows_html += f"""<tr style="border-bottom:1px solid #141c2e">
          <td style="padding:10px 12px"><div style="width:26px;height:26px;background:#162036;color:#60a5fa;border-radius:6px;display:flex;align-items:center;justify-content:center;font-size:11px;font-weight:700">{getattr(rec, 'priority', '')}</div></td>
          <td style="padding:10px 12px;color:#60a5fa;font-weight:600;font-size:13px">{rec.service}</td>
          <td style="padding:10px 12px;color:#94a3b8;font-size:13px">{rec.action}</td>
          <td style="padding:10px 12px;color:#34d399;font-weight:600;font-size:13px">${rec.monthly_savings:.2f}</td>
          <td style="padding:10px 12px;color:#64748b;font-size:13px">${rec.annual_savings:.2f}</td>
          <td style="padding:10px 12px">{effort_badge(rec.effort)}</td>
        </tr>"""

    st.markdown(
        f"""
    <table style="width:100%;border-collapse:collapse;font-family:Inter,sans-serif">
      <thead>
        <tr style="border-bottom:1px solid #1e2a45">
          <th style="padding:9px 12px;font-size:10px;font-weight:600;color:#3d4f6e;text-transform:uppercase;letter-spacing:.8px;text-align:left">#</th>
          <th style="padding:9px 12px;font-size:10px;font-weight:600;color:#3d4f6e;text-transform:uppercase;letter-spacing:.8px;text-align:left">Service</th>
          <th style="padding:9px 12px;font-size:10px;font-weight:600;color:#3d4f6e;text-transform:uppercase;letter-spacing:.8px;text-align:left">Action</th>
          <th style="padding:9px 12px;font-size:10px;font-weight:600;color:#3d4f6e;text-transform:uppercase;letter-spacing:.8px;text-align:left">Monthly Savings</th>
          <th style="padding:9px 12px;font-size:10px;font-weight:600;color:#3d4f6e;text-transform:uppercase;letter-spacing:.8px;text-align:left">Annual Savings</th>
          <th style="padding:9px 12px;font-size:10px;font-weight:600;color:#3d4f6e;text-transform:uppercase;letter-spacing:.8px;text-align:left">Effort</th>
        </tr>
      </thead>
      <tbody>{rows_html}</tbody>
    </table>
    """,
        unsafe_allow_html=True,
    )
    st.markdown("</div>", unsafe_allow_html=True)

    b1, b2 = st.columns(2)

    with b1:
        st.markdown(
            '<div class="section-card"><div class="section-title"><span class="section-title-dot" style="background:#f59e0b"></span>EC2 Pricing Model Comparison</div>',
            unsafe_allow_html=True,
        )
        ec2 = rd["services"].get("EC2", {})
        base = ec2.get("monthly_cost", 0)
        fig_ec2 = go.Figure(
            go.Bar(
                x=["On-Demand", "Reserved 1yr", "Spot"],
                y=[round(base, 2), round(base * 0.60, 2), round(base * 0.35, 2)],
                marker=dict(color=["#1e3a5f", "#1d4ed8", "#2563eb"]),
                text=[f"${base:.2f}", f"${base * 0.60:.2f}", f"${base * 0.35:.2f}"],
                textposition="outside",
                textfont=dict(color="#94a3b8", size=11),
            )
        )
        fig_ec2.update_layout(
            paper_bgcolor="rgba(0,0,0,0)",
            plot_bgcolor="rgba(0,0,0,0)",
            margin=dict(t=10, b=10, l=10, r=10),
            height=200,
            xaxis=dict(showgrid=False, tickfont=dict(color="#64748b")),
            yaxis=dict(showgrid=True, gridcolor="#1e2a45", tickprefix="$", tickfont=dict(color="#4a5a7a")),
        )
        st.plotly_chart(fig_ec2, use_container_width=True)
        st.markdown("</div>", unsafe_allow_html=True)

    with b2:
        top_service = max(rd["services"].items(), key=lambda x: x[1]["monthly_cost"])
        service_name, service_data = top_service
        breakdown = service_data.get("breakdown", {})
        total_bd = sum(breakdown.values()) or 1
        st.markdown(
            f'<div class="section-card"><div class="section-title"><span class="section-title-dot" style="background:#f43f5e"></span>{service_name} Breakdown · ${service_data["monthly_cost"]:.2f}/mo</div>',
            unsafe_allow_html=True,
        )
        bars_html = ""
        for item, val in breakdown.items():
            pct = int((val / total_bd) * 100)
            bars_html += f"""
            <div style="display:flex;align-items:center;gap:10px;margin-bottom:10px">
              <div style="font-size:12px;color:#64748b;width:80px;text-transform:capitalize">{item}</div>
              <div style="flex:1;height:5px;background:#1e2a45;border-radius:3px;overflow:hidden">
                <div style="width:{pct}%;height:5px;background:linear-gradient(90deg,#3b82f6,#6366f1);border-radius:3px"></div>
              </div>
              <div style="font-size:12px;color:#94a3b8;min-width:55px;text-align:right">${val:.2f}</div>
            </div>"""

        levers = service_data.get("savings_levers", [])[:3]
        levers_html = "".join(
            [
                f'<div style="font-size:12px;color:#64748b;padding:6px 0;border-bottom:1px solid #141c2e">→ {lever}</div>'
                for lever in levers
            ]
        )
        st.markdown(
            f"""
        <div style="margin-top:4px">{bars_html}</div>
        <div style="border-top:1px solid #1e2a45;margin:12px 0;padding-top:10px">
          <div style="font-size:10px;color:#3d4f6e;text-transform:uppercase;letter-spacing:.8px;font-weight:600;margin-bottom:8px">Savings Levers</div>
          {levers_html}
        </div></div>""",
            unsafe_allow_html=True,
        )

    # ADD NEW SECTIONS BELOW THIS LINE

    # ── FORECAST SECTION ──
    st.markdown('---')
    st.subheader('📈 Cost Forecast')
    from forecasting.forecast_engine import forecast_costs
    f_col1, f_col2 = st.columns([1, 1])
    with f_col1:
        growth = st.slider('Monthly growth rate (%)', 0.0, 20.0, 5.0, 0.5)
    with f_col2:
        periods = st.radio('Forecast period', [6, 12], horizontal=True)
    result = forecast_costs(
        monthly_cost=rd['total_monthly_cost'],
        monthly_savings=total_savings,
        growth_rate_pct=growth,
        periods=periods
    )
    import plotly.graph_objects as go
    fig_fc = go.Figure()
    fig_fc.add_trace(go.Scatter(x=result.months, y=result.baseline_costs,
        name='Baseline (no changes)', line=dict(color='#f43f5e', width=2, dash='dot')))
    fig_fc.add_trace(go.Scatter(x=result.months, y=result.optimized_costs,
        name='Optimized (all recs applied)', line=dict(color='#34d399', width=2),
        fill='tonexty', fillcolor='rgba(52,211,153,0.08)'))
    fig_fc.update_layout(
        paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
        xaxis=dict(title='Month', gridcolor='#1e2a45', tickfont=dict(color='#4a5a7a')),
        yaxis=dict(title='Cost ($)', gridcolor='#1e2a45', tickprefix='$', tickfont=dict(color='#4a5a7a')),
        legend=dict(font=dict(color='#94a3b8'), bgcolor='rgba(0,0,0,0)'),
        height=300, margin=dict(t=20,b=20,l=20,r=20)
    )
    st.plotly_chart(fig_fc, use_container_width=True)
    fc1, fc2, fc3 = st.columns(3)
    fc1.markdown(f'<div class="metric-card blue"><div class="metric-label">Baseline Annual</div><div class="metric-value">${result.baseline_annual:,.2f}</div></div>', unsafe_allow_html=True)
    fc2.markdown(f'<div class="metric-card green"><div class="metric-label">Optimized Annual</div><div class="metric-value">${result.optimized_annual:,.2f}</div></div>', unsafe_allow_html=True)
    fc3.markdown(f'<div class="metric-card amber"><div class="metric-label">Annual Savings</div><div class="metric-value">${result.total_annual_savings:,.2f}</div></div>', unsafe_allow_html=True)

    # ── BUDGET SIMULATOR SECTION ──
    st.markdown('---')
    st.subheader('💰 Budget Alert Simulator')
    from budgets.budget_analyzer import analyze_budget
    budget_input = st.number_input(
        'Set your monthly budget ($)', min_value=10.0, max_value=10000.0,
        value=float(round(rd['total_monthly_cost'] * 0.80, 0)), step=10.0
    )
    ba = analyze_budget(rd, budget_input)
    bar_color = '#34d399' if ba.utilization_pct <= 80 else '#f59e0b' if ba.utilization_pct <= 100 else '#f43f5e'
    fill_pct = min(100, ba.utilization_pct)
    st.markdown(f'''
<div style="background:#0f1422;border:1px solid #1e2a45;border-radius:12px;padding:18px 20px;margin-bottom:14px">
  <div style="display:flex;justify-content:space-between;margin-bottom:10px">
    <span style="font-size:13px;color:#94a3b8">Monthly Spend vs Budget</span>
    <span style="font-size:13px;font-weight:600;color:{bar_color}">${ba.total_actual:,.2f} / ${ba.total_budget:,.2f}</span>
  </div>
  <div style="height:10px;background:#1e2a45;border-radius:5px;overflow:hidden">
    <div style="width:{fill_pct}%;height:10px;background:{bar_color};border-radius:5px;transition:width .4s"></div>
  </div>
  <div style="font-size:12px;color:#4a5a7a;margin-top:8px">{ba.utilization_pct:.1f}% of budget used
  {"--- OVER BUDGET by $" + str(ba.overage) if ba.is_over_budget else "--- Headroom: $" + str(ba.headroom)}
  </div>
</div>
''', unsafe_allow_html=True)
    if ba.is_over_budget and ba.cuts_needed:
        st.markdown('<div style="color:#f87171;font-size:13px;font-weight:600;margin-bottom:8px">To get under budget, reduce these services:</div>', unsafe_allow_html=True)
        for svc, amt in ba.cuts_needed:
            st.markdown(f'<div style="font-size:13px;color:#94a3b8;padding:4px 0">→ {svc}: reduce by <span style="color:#f87171;font-weight:600">${amt:.2f}/mo</span></div>', unsafe_allow_html=True)

    # ── AI ADVISOR SECTION ──
    st.markdown('---')
    ai_col1, ai_col2, ai_col3 = st.columns([1, 2, 1])
    with ai_col2:
        run_ai = st.button('🤖 Get AI Analysis', use_container_width=True)
    if run_ai:
        from ai.ai_advisor import get_ai_analysis, get_ai_provider_label
        provider_label = get_ai_provider_label()
        with st.spinner(f'Analyzing your costs with {provider_label}...'):
            analysis = get_ai_analysis(rd, recs)
        st.session_state['ai_analysis'] = analysis
        st.session_state['ai_provider_label'] = provider_label
    if 'ai_analysis' in st.session_state:
        provider_label = st.session_state.get('ai_provider_label', 'Configured AI Provider')
        st.markdown(f'''
<div style="background:#0d1f35;border:1px solid #1d4ed8;border-radius:12px;padding:20px 24px;margin-top:12px">
  <div style="display:flex;align-items:center;gap:10px;margin-bottom:14px">
    <div style="background:linear-gradient(135deg,#2563eb,#6366f1);padding:4px 12px;border-radius:20px;font-size:11px;font-weight:700;color:#fff">AI ANALYSIS</div>
    <span style="font-size:12px;color:#4a5a7a">Powered by {provider_label}</span>
  </div>
  <div style="font-size:14px;color:#cbd5e1;line-height:1.8;white-space:pre-wrap">{st.session_state['ai_analysis']}</div>
</div>
''', unsafe_allow_html=True)

# ── SCENARIO COMPARATOR SECTION ──
st.markdown('---')
st.subheader('⚖️  What-If Scenario Comparator')

from scenarios.scenario_manager import run_scenario

st.markdown(
    '<p style="color:#64748b;font-size:13px">'
    'Override settings below and compare against your current baseline.'
    '</p>',
    unsafe_allow_html=True
)

sc1, sc2 = st.columns(2)

with sc1:
    st.markdown(
        '<div style="font-size:12px;color:#60a5fa;font-weight:600;margin-bottom:8px">'
        'Scenario B Overrides</div>',
        unsafe_allow_html=True
    )

    sc_ec2_model = st.selectbox(
        'EC2 Pricing Model',
        ['ON_DEMAND', 'RESERVED_1YR', 'SPOT'],
        key='sc_ec2'
    )

    sc_s3_class = st.selectbox(
        'S3 Storage Class',
        ['STANDARD', 'STANDARD_IA', 'GLACIER', 'INTELLIGENT_TIERING'],
        key='sc_s3'
    )

    sc_rds_az = st.toggle(
        'RDS Multi-AZ',
        value=False,
        key='sc_rds'
    )

    sc_name = st.text_input(
        'Scenario Name',
        value='Optimized Setup',
        key='sc_name'
    )


if 'base_usages' in st.session_state:

    overrides = {
        'EC2': {'pricing_model': sc_ec2_model},
        'S3': {'storage_class': sc_s3_class},
        'RDS': {'multi_az': sc_rds_az}
    }

    scenario_b = run_scenario(
        base_usages=st.session_state['base_usages'],
        overrides=overrides,
        scenario_name=sc_name,
        baseline_cost=rd['total_monthly_cost']
    )

    # Comparison table
    import pandas as pd

    services = list(rd['services'].keys())

    comp_data = {
        'Service': services,
        'Baseline ($)': [rd['services'][s]['monthly_cost'] for s in services],
        f'{sc_name} ($)': [scenario_b.cost_by_service.get(s, 0) for s in services],
        'Difference ($)': [
            round(
                rd['services'][s]['monthly_cost'] -
                scenario_b.cost_by_service.get(s, 0),
                2
            )
            for s in services
        ]
    }

    st.dataframe(
        pd.DataFrame(comp_data),
        use_container_width=True,
        hide_index=True
    )

    sc_m1, sc_m2 = st.columns(2)

    sc_m1.markdown(
        f'<div class="metric-card blue">'
        f'<div class="metric-label">Baseline Total</div>'
        f'<div class="metric-value">${rd["total_monthly_cost"]:,.2f}/mo</div>'
        f'</div>',
        unsafe_allow_html=True
    )

    sc_m2.markdown(
        f'<div class="metric-card green">'
        f'<div class="metric-label">{sc_name} Total</div>'
        f'<div class="metric-value">${scenario_b.total_monthly_cost:,.2f}/mo</div>'
        f'<div class="metric-sub green">'
        f'Save ${scenario_b.savings_vs_baseline:,.2f} '
        f'({scenario_b.savings_pct}%)'
        f'</div></div>',
        unsafe_allow_html=True
    )


# ── IDLE RESOURCE DETECTOR SECTION ──
st.markdown('---')
st.subheader('🔍  Idle Resource Detector')

from cloud_cost_analyzer.optimizer.idle_detector import detect_idle_resources

if 'base_usages' in st.session_state:

    idle_warnings = detect_idle_resources(
        st.session_state['base_usages'],
        rd['services']
    )

    if not idle_warnings:
        st.markdown(
            '<div style="color:#34d399;font-size:13px">'
            'No idle or over-provisioned resources detected.'
            '</div>',
            unsafe_allow_html=True
        )

    else:
        severity_colors = {
            'High': '#f43f5e',
            'Medium': '#f59e0b',
            'Low': '#60a5fa'
        }

        for w in idle_warnings:
            col = severity_colors.get(w.severity, '#94a3b8')

            waste_str = (
                f'~${w.estimated_waste:.2f}/mo wasted'
                if w.estimated_waste > 0
                else 'No direct waste'
            )

            st.markdown(
                f'<div style="background:#0f1422;border-left:3px solid {col};'
                f'border-radius:0 8px 8px 0;padding:12px 16px;margin-bottom:8px">'
                f'<div style="display:flex;justify-content:space-between;margin-bottom:6px">'
                f'<span style="font-size:13px;font-weight:600;color:{col}">{w.service} - {w.resource_detail}</span>'
                f'<span style="font-size:11px;background:{col}22;color:{col};padding:2px 8px;border-radius:20px">{w.severity}</span>'
                f'</div>'
                f'<div style="font-size:13px;color:#94a3b8;margin-bottom:4px">{w.reason}</div>'
                f'<div style="font-size:12px;color:#64748b">-&gt; {w.action} &middot; '
                f'<span style="color:{col}">{waste_str}</span></div>'
                f'</div>',
                unsafe_allow_html=True,
            )

# ── REGION COMPARATOR SECTION ── 
st.markdown('---') 
st.subheader('🌍  Multi-Region Cost Comparator') 
 
from regions.region_comparator import compare_regions 
from config import AWS_REGION 
 
if 'report_dict' in st.session_state:
    rd = st.session_state['report_dict']
    region_data = compare_regions(rd['total_monthly_cost'], AWS_REGION)

    labels = [r.region_label for r in region_data]
    values = [r.monthly_cost for r in region_data]
    colors = ['#1d4ed8' if r.region_code == AWS_REGION else '#1e3a5f' for r in region_data]

    fig_reg = go.Figure(go.Bar(
        x=values, y=labels, orientation='h',
        marker=dict(color=colors, cornerradius=4),
        text=[f'${v:,.2f}' for v in values],
        textposition='outside', textfont=dict(color='#94a3b8', size=11)
    ))
    fig_reg.update_layout(
        paper_bgcolor='rgba(0,0,0,0)', plot_bgcolor='rgba(0,0,0,0)',
        height=240, margin=dict(t=10, b=10, l=10, r=80),
        xaxis=dict(title='Monthly Cost ($)', gridcolor='#1e2a45', tickprefix='$',
                   tickfont=dict(color='#4a5a7a')),
        yaxis=dict(showgrid=False, tickfont=dict(color='#64748b', size=12))
    )
    st.plotly_chart(fig_reg, use_container_width=True)

    # Show cheapest region callout
    cheapest = region_data[0]
    if cheapest.region_code != AWS_REGION and cheapest.savings_vs_current > 0:
        st.markdown(f'''<div style="background:#052e16;border:1px solid #166534;border-radius:8px;
            padding:10px 14px;font-size:13px;color:#34d399">
            💡 Cheapest region: <strong>{cheapest.region_label}</strong> at
            <strong>${cheapest.monthly_cost:,.2f}/mo</strong> - save
            <strong>${cheapest.savings_vs_current:,.2f}/mo</strong> vs your current region.
        </div>''', unsafe_allow_html=True)
else:
    st.caption('Run "Calculate Costs" to compare estimated costs across regions.')
    