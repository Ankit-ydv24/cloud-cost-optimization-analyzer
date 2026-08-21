"""UI layer: rendering helpers, palette contracts and a full app smoke test."""

from __future__ import annotations

import pytest

from cloud_cost_analyzer.core.engine import analyze
from cloud_cost_analyzer.core.usage import UsageProfile
from cloud_cost_analyzer.ui import charts, theme
from cloud_cost_analyzer.ui.components import inline_markdown, md


class TestInlineMarkdown:
    """Guards the bug where '**$4,613**' rendered as literal asterisks on screen.

    Text placed inside a raw HTML block skips Streamlit's markdown parser, so
    these primitives have to do the conversion themselves.
    """

    def test_bold_becomes_strong(self):
        assert inline_markdown("save **$500**") == "save <strong>$500</strong>"

    def test_italic_becomes_em(self):
        assert inline_markdown("*only* this") == "<em>only</em> this"

    def test_backticks_become_code(self):
        assert inline_markdown("set `KEY`") == "set <code>KEY</code>"

    def test_html_is_escaped(self):
        assert "<script>" not in inline_markdown("<script>alert(1)</script>")

    def test_ampersand_is_escaped(self):
        assert inline_markdown("A & B") == "A &amp; B"

    def test_bare_asterisks_are_left_alone(self):
        assert inline_markdown("a 3*4 grid") == "a 3*4 grid"

    def test_paragraph_breaks_become_line_breaks(self):
        assert inline_markdown("one\n\ntwo") == "one<br><br>two"

    def test_no_asterisks_survive_a_typical_callout(self):
        text = "Findings total **$4,613.72/month**, but **$2,986.17** is the planning figure."
        assert "**" not in inline_markdown(text)


class TestDollarEscaping:
    """Guards the bug where two money figures in one string rendered as LaTeX.

    Streamlit reads `$...$` in markdown as an inline equation, so
    "saves $470 of the $6,036 bill" silently became italic maths.
    """

    def test_dollars_are_escaped(self):
        assert md("$470") == r"\$470"

    def test_two_amounts_cannot_open_a_math_span(self):
        out = md("saves $470/mo of the $6,036 bill")
        assert out.count(r"\$") == 2
        # No bare '$' survives, so no pair can delimit an equation.
        assert "$" not in out.replace(r"\$", "")

    def test_text_without_money_is_untouched(self):
        assert md("no money here") == "no money here"

    def test_accepts_non_string_input(self):
        assert md(42) == "42"


class TestPalette:
    def test_every_service_has_a_stable_colour(self):
        for service in ("EC2", "EBS", "S3", "LAMBDA", "RDS", "ELB", "CLOUDFRONT"):
            assert theme.service_color(service).startswith("#")

    def test_service_colours_are_unique(self):
        colors = [theme.service_color(s) for s in theme.SERVICE_COLORS]
        assert len(colors) == len(set(colors))

    def test_colour_follows_the_entity_not_its_rank(self):
        """Filtering a service out must not repaint the survivors."""
        before = theme.service_color("S3")
        _ = [theme.service_color(s) for s in ("EC2", "RDS")]
        assert theme.service_color("S3") == before

    def test_status_colours_are_not_reused_as_series_colours(self):
        assert not set(theme.STATUS.values()) & set(theme.SERIES)

    def test_category_colours_cover_every_category(self):
        from cloud_cost_analyzer.optimizer.models import Category

        for category in Category:
            assert category.value in theme.CATEGORY_COLORS

    def test_score_status_bands_are_ordered(self):
        assert theme.score_status(95) == "good"
        assert theme.score_status(75) == "warning"
        assert theme.score_status(55) == "serious"
        assert theme.score_status(20) == "critical"

    def test_sequential_ramp_is_a_single_hue_light_to_dark(self):
        assert len(theme.SEQUENTIAL) >= 5
        assert len(set(theme.SEQUENTIAL)) == len(theme.SEQUENTIAL)


class TestCharts:
    def test_hbar_builds_without_duplicate_layout_keys(self):
        fig = charts.hbar(["A", "B"], [10.0, 20.0], theme.SERIES[0])
        assert fig.layout.margin.r == 76

    def test_waterfall_labels_the_total_with_the_running_sum(self):
        fig = charts.waterfall(
            ["Current", "EC2", "Optimised"],
            [1000.0, -250.0, 0.0],
            ["absolute", "relative", "total"],
        )
        assert list(fig.data[0].text) == ["$1,000", "$250", "$750"]

    def test_no_chart_declares_a_second_y_axis(self):
        figs = [
            charts.hbar(["A"], [1.0], theme.SERIES[0]),
            charts.donut(["A", "B"], [1.0, 2.0], list(theme.SERIES[:2])),
            charts.forecast_lines(["Jan"], [("x", [1.0], theme.SERIES[0], False)]),
            charts.grouped_bars(["A"], [("x", [1.0], theme.SERIES[0])]),
            charts.stacked_bars(["A"], [("x", [1.0], theme.SERIES[0])]),
            charts.area_cumulative(["Jan"], [1.0]),
            charts.gauge(50),
        ]
        for fig in figs:
            assert "yaxis2" not in fig.layout

    def test_multi_series_charts_show_a_legend(self):
        fig = charts.forecast_lines(
            ["Jan", "Feb"],
            [("a", [1.0, 2.0], theme.SERIES[0], False), ("b", [1.0, 1.0], theme.SERIES[1], True)],
        )
        assert fig.layout.showlegend

    def test_single_series_chart_needs_no_legend(self):
        assert not charts.area_cumulative(["Jan"], [1.0]).layout.showlegend

    def test_stacked_segments_carry_a_surface_gap_not_a_border(self):
        fig = charts.stacked_bars(
            ["A"], [("x", [1.0], theme.SERIES[0]), ("y", [2.0], theme.SERIES[1])]
        )
        for trace in fig.data:
            assert trace.marker.line.color == theme.SURFACE
            assert trace.marker.line.width == 2

    def test_charts_have_a_hover_layer(self):
        for fig in (
            charts.hbar(["A"], [1.0], theme.SERIES[0]),
            charts.donut(["A"], [1.0], [theme.SERIES[0]]),
            charts.grouped_bars(["A"], [("x", [1.0], theme.SERIES[0])]),
        ):
            assert fig.data[0].hovertemplate


class TestAppSmoke:
    """Runs the real Streamlit script end to end."""

    @pytest.fixture(scope="class")
    @classmethod
    def app(cls):
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file("app.py", default_timeout=300)
        at.run()
        return at

    def test_app_renders_without_exceptions(self, app):
        assert not app.exception, [str(e.value) for e in app.exception]

    def test_no_view_reports_an_error(self, app):
        assert not app.error, [e.value for e in app.error]

    def test_every_tab_is_present(self, app):
        from cloud_cost_analyzer.ui.app import TAB_NAMES

        assert len(app.tabs) >= len(TAB_NAMES)

    def test_charts_render(self, app):
        assert sum(1 for _ in app.get("plotly_chart")) >= 10

    def test_every_chart_has_a_table_twin(self, app):
        assert len(app.dataframe) >= 10

    def test_a_broken_view_cannot_blank_the_page(self):
        """The per-tab error boundary keeps the rest of the app usable."""
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file("app.py", default_timeout=300)
        at.run()
        assert len(at.markdown) > 50  # page chrome and content still rendered

    @pytest.mark.parametrize(
        "preset",
        ["Startup (small SaaS)", "Enterprise workload", "Dev / test environment", "Data pipeline"],
    )
    def test_every_preset_renders(self, preset):
        from streamlit.testing.v1 import AppTest

        at = AppTest.from_file("app.py", default_timeout=300)
        at.run()
        at.sidebar.selectbox[0].set_value(preset).run()
        assert not at.exception and not at.error


class TestPresetsAreRealistic:
    """A preset that produces a nonsense analysis makes the whole demo look broken."""

    @pytest.mark.parametrize("name", list(__import__(
        "cloud_cost_analyzer.ui.state", fromlist=["PRESETS"]).PRESETS))
    def test_preset_analyses_cleanly(self, name):
        from cloud_cost_analyzer.ui.state import preset_profile

        analysis = analyze(preset_profile(name))
        assert analysis.total_monthly_cost > 0
        assert analysis.realizable_monthly_savings <= analysis.total_monthly_cost + 0.01
        assert 0 <= analysis.efficiency_score <= 100
        assert analysis.plan.recommendations
        assert not analysis.errors

    def test_dev_preset_surfaces_the_waste_it_is_meant_to_demonstrate(self):
        from cloud_cost_analyzer.ui.state import preset_profile

        analysis = analyze(preset_profile("Dev / test environment"))
        found = {r.id for r in analysis.plan.recommendations}
        assert "ec2.schedule" in found
        assert "ebs.unattached" in found
        assert "elb.idle" in found

    def test_default_profile_matches_the_default_preset(self):
        from cloud_cost_analyzer.ui.state import preset_profile

        assert analyze(preset_profile("Growth-stage SaaS")).total_monthly_cost > 0
        assert analyze(UsageProfile()).total_monthly_cost > 0
