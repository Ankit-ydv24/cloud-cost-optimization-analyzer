"""The sidebar: workload presets, region, and per-service usage inputs.

Widgets write straight into a rebuilt :class:`UsageProfile` on every run, so
there is no Calculate button and no state where the controls and the dashboard
disagree. Validation errors surface inline instead of blanking the page.
"""

from __future__ import annotations

import json

import streamlit as st

from cloud_cost_analyzer.core.pricing import load_catalog
from cloud_cost_analyzer.core.settings import get_settings
from cloud_cost_analyzer.core.usage import (
    ENVIRONMENTS,
    CloudFrontUsage,
    EBSUsage,
    EC2Usage,
    ELBUsage,
    LambdaUsage,
    RDSUsage,
    S3Usage,
    UsageProfile,
)
from cloud_cost_analyzer.ui import state, theme


def _brand() -> None:
    st.markdown(
        f'<div style="display:flex;align-items:center;gap:11px;padding:2px 0 15px;'
        f'border-bottom:1px solid {theme.BORDER};margin-bottom:15px">'
        f'<div style="width:34px;height:34px;background:{theme.SERIES[0]};border-radius:9px;'
        f'display:flex;align-items:center;justify-content:center;font-size:17px;flex:none">◈</div>'
        f"<div><div style=\"font-size:15px;font-weight:700;color:{theme.INK};"
        f'letter-spacing:-.02em">CloudLens</div>'
        f'<div style="font-size:11px;color:{theme.INK_MUTED}">AWS cost intelligence</div></div>'
        f"</div>",
        unsafe_allow_html=True,
    )


def _group_label(text: str) -> None:
    st.markdown(
        f'<div style="font-size:10px;font-weight:700;color:{theme.INK_FAINT};'
        f'letter-spacing:.11em;text-transform:uppercase;margin:14px 0 7px">{text}</div>',
        unsafe_allow_html=True,
    )


def _index(options: list, value, fallback: int = 0) -> int:
    try:
        return options.index(value)
    except ValueError:
        return fallback


def render() -> UsageProfile:
    """Draw the sidebar and return the profile it describes."""
    catalog = load_catalog()
    current = state.profile()

    with st.sidebar:
        _brand()

        # --- Workload preset ------------------------------------------------
        preset_names = list(state.PRESETS)
        chosen = st.selectbox(
            "Workload profile",
            preset_names,
            index=_index(preset_names, current.name, _index(preset_names, "Growth-stage SaaS")),
            help="A realistic starting point. Every value below stays editable.",
        )
        if chosen != current.name:
            state.set_profile(state.preset_profile(chosen, current.region))
            current = state.profile()
        st.caption(state.PRESETS[chosen]["description"])

        # --- Region ---------------------------------------------------------
        regions = list(catalog.regions())
        region = st.selectbox(
            "AWS region",
            regions,
            index=_index(regions, current.region),
            format_func=lambda code: f"{catalog.region(code).label}  ·  {code}",
            help="Region changes storage, compute and transfer rates independently.",
        )

        u = current.usages

        # --- EC2 ------------------------------------------------------------
        _group_label("Compute")
        with st.expander("EC2", expanded=False):
            ec2: EC2Usage = u["EC2"]
            types = catalog.ec2_instance_types()
            terms = list(catalog.ec2_terms())
            instance_type = st.selectbox("Instance type", types, _index(types, ec2.instance_type), key="ec2_type")
            spec = catalog.ec2_spec(instance_type)
            st.caption(f"{spec.vcpu} vCPU · {spec.memory_gib:g} GiB · {spec.arch}")
            c1, c2 = st.columns(2)
            instance_count = c1.number_input("Instances", 0, 5000, ec2.instance_count, key="ec2_count")
            os_name = c2.selectbox("OS", ["Linux", "Windows"], _index(["Linux", "Windows"], ec2.os), key="ec2_os")
            hours = st.slider("Hours per month", 0, 730, int(ec2.hours_per_month), key="ec2_hours",
                              help="730 = always on. 264 ≈ weekday business hours.")
            pricing_model = st.selectbox(
                "Purchase option", terms, _index(terms, ec2.pricing_model),
                format_func=lambda t: catalog.ec2_terms()[t]["label"], key="ec2_term",
            )
            cpu = st.slider("Avg CPU utilisation %", 0, 100, int(ec2.cpu_utilization_pct), key="ec2_cpu")
            mem = st.slider("Avg memory utilisation %", 0, 100, int(ec2.memory_utilization_pct), key="ec2_mem")
            env = st.selectbox("Environment", list(ENVIRONMENTS),
                               _index(list(ENVIRONMENTS), ec2.environment), key="ec2_env")

        # --- Lambda ---------------------------------------------------------
        with st.expander("Lambda", expanded=False):
            lam: LambdaUsage = u["LAMBDA"]
            requests = st.number_input("Requests / month", 0, 10_000_000_000,
                                       int(lam.requests_per_month), step=100_000, key="lam_req")
            duration = st.number_input("Avg duration (ms)", 1, 900_000, int(lam.avg_duration_ms), key="lam_dur")
            memories = catalog.lambda_memory_options()
            memory = st.selectbox("Memory (MB)", memories, _index(memories, lam.memory_mb), key="lam_mem")
            peak = st.number_input("Peak memory used (MB)", 0, 10_240,
                                   min(int(lam.peak_memory_used_mb), int(memory)), key="lam_peak",
                                   help="From the REPORT log line. Drives the memory-rightsizing finding.")
            arch = st.radio("Architecture", ["x86_64", "arm64"],
                            _index(["x86_64", "arm64"], lam.architecture), horizontal=True, key="lam_arch")
            pc = st.number_input("Provisioned concurrency", 0, 10_000,
                                 int(lam.provisioned_concurrency), key="lam_pc")
            pc_hours = st.slider("Provisioned hours / month", 0, 730,
                                 int(lam.provisioned_hours), key="lam_pch") if pc else 0.0

        # --- Storage --------------------------------------------------------
        _group_label("Storage")
        with st.expander("EBS", expanded=False):
            ebs: EBSUsage = u["EBS"]
            vol_types = catalog.ebs_volume_types()
            volume_type = st.selectbox("Volume type", vol_types, _index(vol_types, ebs.volume_type),
                                       format_func=lambda v: catalog.ebs_volume(v)["label"], key="ebs_type")
            c1, c2 = st.columns(2)
            size_gb = c1.number_input("Size (GB)", 1, 65_536, int(ebs.size_gb), key="ebs_size")
            volume_count = c2.number_input("Volumes", 0, 5000, int(ebs.volume_count), key="ebs_count")
            used_gb = st.slider("Used (GB)", 0, int(size_gb), min(int(ebs.used_gb), int(size_gb)), key="ebs_used")
            iops = st.number_input("Provisioned IOPS", 0, 256_000, int(ebs.iops), step=100, key="ebs_iops")
            throughput = st.number_input("Throughput (MB/s)", 0, 4000, int(ebs.throughput_mbps), key="ebs_tp")
            snapshot_gb = st.number_input("Snapshot storage (GB)", 0, 1_000_000,
                                          int(ebs.snapshot_gb), step=10, key="ebs_snap")
            attached = st.toggle("Attached to an instance", value=bool(ebs.attached), key="ebs_att")

        with st.expander("S3", expanded=False):
            s3: S3Usage = u["S3"]
            classes = catalog.s3_storage_classes()
            storage_class = st.selectbox("Storage class", classes, _index(classes, s3.storage_class),
                                         format_func=lambda c: catalog.s3_class(c)["label"], key="s3_class")
            storage_gb = st.number_input("Storage (GB)", 0, 100_000_000, int(s3.storage_gb),
                                         step=100, key="s3_gb")
            object_count = st.number_input("Object count", 0, 10_000_000_000, int(s3.object_count),
                                           step=100_000, key="s3_obj")
            cold_pct = st.slider("Rarely-accessed share %", 0, 100, int(s3.cold_data_pct), key="s3_cold",
                                 help="Drives the lifecycle-tiering recommendations.")
            c1, c2 = st.columns(2)
            put_requests = c1.number_input("PUT / month", 0, 10_000_000_000,
                                           int(s3.put_requests), step=10_000, key="s3_put")
            get_requests = c2.number_input("GET / month", 0, 100_000_000_000,
                                           int(s3.get_requests), step=10_000, key="s3_get")
            transfer_gb = st.number_input("Egress to internet (GB)", 0, 10_000_000,
                                          int(s3.data_transfer_gb), step=10, key="s3_out")
            multipart_gb = st.number_input("Incomplete multipart (GB)", 0, 1_000_000,
                                           int(s3.incomplete_multipart_gb), key="s3_mpu")
            versioning = st.toggle("Versioning enabled", value=bool(s3.versioning_enabled), key="s3_ver")

        # --- Database -------------------------------------------------------
        _group_label("Database")
        with st.expander("RDS", expanded=False):
            rds: RDSUsage = u["RDS"]
            db_types = catalog.rds_instance_types()
            engines = catalog.rds_engines()
            rds_terms = list(catalog.rds_terms())
            storage_types = catalog.rds_storage_types()
            db_type = st.selectbox("Instance class", db_types, _index(db_types, rds.instance_type), key="rds_type")
            engine = st.selectbox("Engine", engines, _index(engines, rds.engine),
                                  format_func=lambda e: catalog.rds_engine(e)["label"], key="rds_engine")
            c1, c2 = st.columns(2)
            rds_storage_gb = c1.number_input("Storage (GB)", 20, 65_536, int(rds.storage_gb), key="rds_gb")
            storage_type = c2.selectbox("Storage type", storage_types,
                                        _index(storage_types, rds.storage_type), key="rds_st")
            provisioned_iops = st.number_input("Provisioned IOPS", 0, 256_000,
                                               int(rds.provisioned_iops), step=1000, key="rds_iops") \
                if storage_type in ("gp3", "io1") else 0
            rds_hours = st.slider("Hours per month", 0, 730, int(rds.hours_per_month), key="rds_hours")
            rds_term = st.selectbox("Purchase option", rds_terms, _index(rds_terms, rds.pricing_model),
                                    format_func=lambda t: catalog.rds_terms()[t]["label"], key="rds_term")
            backup_days = st.slider("Backup retention (days)", 0, 35, int(rds.backup_retention_days), key="rds_bk")
            rds_cpu = st.slider("Avg CPU utilisation %", 0, 100, int(rds.cpu_utilization_pct), key="rds_cpu")
            rds_conn = st.slider("Connection pool utilisation %", 0, 100,
                                 int(rds.connection_utilization_pct), key="rds_conn")
            multi_az = st.toggle("Multi-AZ", value=bool(rds.multi_az), key="rds_az")
            rds_env = st.selectbox("Environment", list(ENVIRONMENTS),
                                   _index(list(ENVIRONMENTS), rds.environment), key="rds_env")

        # --- Networking -----------------------------------------------------
        _group_label("Networking")
        with st.expander("Load balancing", expanded=False):
            elb: ELBUsage = u["ELB"]
            lb_types = catalog.elb_types()
            lb_type = st.selectbox("Type", lb_types, _index(lb_types, elb.lb_type),
                                   format_func=lambda t: catalog.elb_rates(t, region)["label"], key="elb_type")
            c1, c2 = st.columns(2)
            lb_count = c1.number_input("Count", 0, 500, int(elb.lb_count), key="elb_count")
            target_count = c2.number_input("Healthy targets", 0, 5000, int(elb.target_count), key="elb_tg")
            elb_hours = st.slider("Hours per month", 0, 730, int(elb.hours_per_month), key="elb_hours")
            lcu = st.number_input("Capacity units / hour", 0.0, 5000.0,
                                  float(elb.lcu_per_hour), step=0.1, key="elb_lcu")
            processed_gb = st.number_input("Data processed (GB)", 0, 10_000_000,
                                           int(elb.processed_gb), key="elb_gb") \
                if lb_type == "CLB" else float(elb.processed_gb)

        with st.expander("CloudFront", expanded=False):
            cf: CloudFrontUsage = u["CLOUDFRONT"]
            price_classes = catalog.cloudfront_price_classes()
            cf_transfer = st.number_input("Data transfer out (GB)", 0, 100_000_000,
                                          int(cf.data_transfer_gb), step=100, key="cf_gb")
            cf_requests = st.number_input("Requests / month", 0, 100_000_000_000,
                                          int(cf.requests), step=1_000_000, key="cf_req")
            price_class = st.selectbox("Price class", price_classes, _index(price_classes, cf.price_class),
                                       format_func=lambda p: catalog.cloudfront_price_class(p)["label"],
                                       key="cf_pc")
            hit_ratio = st.slider("Cache hit ratio %", 0, 100, int(cf.cache_hit_ratio_pct), key="cf_chr",
                                  help="Every miss is an origin fetch billed as regional egress.")
            invalidations = st.number_input("Invalidation paths / month", 0, 1_000_000,
                                            int(cf.invalidation_paths), key="cf_inv")
            compression = st.toggle("Compression enabled", value=bool(cf.compression_enabled), key="cf_gz")

        # --- Data & settings ------------------------------------------------
        _group_label("Data")
        uploaded = st.file_uploader("Import usage profile (JSON)", type="json", key="upload")
        if uploaded is not None:
            try:
                state.set_profile(state.import_profile(uploaded.getvalue()))
                st.success("Profile imported.")
                st.rerun()
            except (json.JSONDecodeError, TypeError, ValueError) as exc:
                st.error(f"Could not read that file: {exc}")

        # Scoped to this session, not the process: os.environ is shared by every
        # user of a deployed Streamlit server, so one viewer's toggle must not
        # change what another viewer sees.
        st.session_state[state.LIVE_PRICING_KEY] = st.toggle(
            "Live AWS pricing",
            value=st.session_state.get(state.LIVE_PRICING_KEY, get_settings().live_pricing),
            help="Query the AWS Price List API instead of the bundled catalog. "
            "Requires AWS credentials; falls back to the catalog on any failure.",
        )

        st.caption(
            f"Prices: {catalog.meta.get('source', 'AWS list prices')} · "
            f"captured {catalog.meta.get('captured', 'n/a')}"
        )

    # --- Assemble the profile from the widget values ------------------------
    return UsageProfile(
        name=chosen,
        region=region,
        usages={
            "EC2": EC2Usage(
                instance_type=instance_type, region=region, hours_per_month=float(hours),
                instance_count=int(instance_count), os=os_name, pricing_model=pricing_model,
                cpu_utilization_pct=float(cpu), memory_utilization_pct=float(mem), environment=env,
            ),
            "EBS": EBSUsage(
                volume_type=volume_type, size_gb=float(size_gb), region=region, iops=int(iops),
                throughput_mbps=int(throughput), volume_count=int(volume_count),
                used_gb=float(used_gb), attached=bool(attached), snapshot_gb=float(snapshot_gb),
            ),
            "S3": S3Usage(
                storage_gb=float(storage_gb), region=region, put_requests=int(put_requests),
                get_requests=int(get_requests), data_transfer_gb=float(transfer_gb),
                storage_class=storage_class, object_count=int(object_count),
                cold_data_pct=float(cold_pct), versioning_enabled=bool(versioning),
                incomplete_multipart_gb=float(multipart_gb),
            ),
            "LAMBDA": LambdaUsage(
                requests_per_month=int(requests), avg_duration_ms=float(duration),
                memory_mb=int(memory), region=region, architecture=arch,
                peak_memory_used_mb=int(peak), provisioned_concurrency=int(pc),
                provisioned_hours=float(pc_hours),
            ),
            "RDS": RDSUsage(
                instance_type=db_type, engine=engine, storage_gb=float(rds_storage_gb), region=region,
                multi_az=bool(multi_az), hours_per_month=float(rds_hours), storage_type=storage_type,
                provisioned_iops=int(provisioned_iops), backup_retention_days=int(backup_days),
                cpu_utilization_pct=float(rds_cpu), connection_utilization_pct=float(rds_conn),
                pricing_model=rds_term, environment=rds_env,
            ),
            "ELB": ELBUsage(
                lb_type=lb_type, hours_per_month=float(elb_hours), region=region,
                lcu_per_hour=float(lcu), lb_count=int(lb_count),
                processed_gb=float(processed_gb), target_count=int(target_count),
            ),
            "CLOUDFRONT": CloudFrontUsage(
                data_transfer_gb=float(cf_transfer), requests=int(cf_requests), region=region,
                price_class=price_class, cache_hit_ratio_pct=float(hit_ratio),
                invalidation_paths=int(invalidations), compression_enabled=bool(compression),
            ),
        },
    )
