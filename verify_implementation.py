import sqlite3
import ast

# Check if db.py has valid Python syntax
try:
    with open('attendance_system/db.py', 'r') as f:
        content = f.read()
    ast.parse(content)
    print('✓ db.py has valid Python syntax')
except SyntaxError as e:
    print(f'✗ Syntax Error: {e}')

# Check if role column exists
if 'role TEXT' in content:
    print('✓ role column found in SCHEMA')
else:
    print('✗ role column NOT found in SCHEMA')

# Check if role is in upsert_user
if 'role=' in content or 'role' in content.split('upsert_user')[1].split('def')[0] if 'upsert_user' in content else '':
    print('✓ role parameter found in upsert_user')
else:
    print('✗ role parameter NOT found in upsert_user')

# Check users.html for role dropdown
try:
    with open('attendance_system/templates/users.html', 'r') as f:
        html = f.read()
    if 'role' in html.lower() and 'teacher' in html.lower():
        print('✓ users.html has role/teacher options')
    else:
        print('✗ users.html missing role/teacher options')
except FileNotFoundError:
    print('✗ users.html not found')