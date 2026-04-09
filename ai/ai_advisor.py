import anthropic
import json
import os


def get_ai_analysis(report_dict: dict, recommendations: list) -> str:
    recs_summary = [
        {'service': r.service, 'action': r.action,
         'monthly_savings': r.monthly_savings, 'effort': r.effort}
        for r in recommendations[:10]
    ]
    cost_summary = {
        'total_monthly_cost': report_dict['total_monthly_cost'],
        'total_annual_cost': report_dict['total_annual_cost'],
        'services': {
            name: {
                'monthly_cost': data['monthly_cost'],
                'percent_of_total': data['percent_of_total'],
                'savings_levers': data['savings_levers']
            }
            for name, data in report_dict['services'].items()
        },
        'top_recommendations': recs_summary
    }
    prompt = f'''You are an AWS FinOps expert.
Analyze the following AWS cost report and provide a structured analysis.

Cost Report:
{json.dumps(cost_summary, indent=2)}

Respond in exactly 3 paragraphs with these headings:
**Cost Drivers:** Explain what is driving the most cost, with specific dollar amounts and percentages.
**Immediate Actions:** List the top 3 changes the team should make this week, with exact expected dollar savings.
**Long-Term Recommendations:** Suggest 2-3 architectural changes to reduce costs over the next 6-12 months.

Keep the total response under 250 words. Use plain English, no jargon.'''

    try:
        client = anthropic.Anthropic(api_key=os.environ.get('ANTHROPIC_API_KEY'))
        message = client.messages.create(
            model='claude-sonnet-4-6',
            max_tokens=600,
            messages=[{'role': 'user', 'content': prompt}]
        )
        return message.content[0].text
    except Exception as e:
        return f'AI analysis unavailable: {str(e)}'
