## FIX: Delete inspect.py to Fix SyntaxError

**Please run THIS EXACT COMMAND in your cmd or PowerShell:**

```bash
cd C:\Users\Lenovo\OneDrive\Desktop\attendance_system
del /f /q inspect.py
```

Or using PowerShell:
```bash
Remove-Item -Path "C:\Users\Lenovo\OneDrive\Desktop\attendance_system\inspect.py" -Force
```

### After deleting, run:
```bash
python run.py
```

The system should now start successfully without the SyntaxError.

### Why this helps:
The `inspect.py` file was created during my debugging session and has invalid Python syntax at line 1. Python was trying to import this file instead of the standard library `inspect` module, causing the error you saw:

```
SyntaxError: invalid syntax (inspect.py, line 1)
```

After deleting this file, Python will import the correct standard library module, and your `python run.py` command should work.

### Core files that must remain:
- `attendance_system/db.py` - Database with role column and leaves table
- `attendance_system/app.py` - Flask application (with fixed /health route)
- `attendance_system/templates/users.html` - User interface with role dropdown and leave buttons

These are the only files needed for the system to work properly.