The error is: "AssertionError: View function mapping is overwriting an existing endpoint function: health"

This means the /health route is defined twice in app.py. I need to check and remove the duplicate.

Let me check the app.py file to find both /health routes and remove the duplicate.