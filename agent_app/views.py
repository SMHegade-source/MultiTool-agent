from django.shortcuts import render

from multi_tool_agent import ToolError, handle_query


def index(request):
    query = ''
    result = ''
    error = ''
    if request.method == 'POST':
        query = request.POST.get('query', '').strip()
        if query:
            try:
                result = handle_query(query)
            except ToolError as exc:
                error = str(exc)
            except Exception as exc:
                error = f'Unexpected error: {exc}'
        else:
            error = 'Please enter a query for the agent.'
    return render(request, 'agent_app/index.html', {
        'query': query,
        'result': result,
        'error': error,
    })
