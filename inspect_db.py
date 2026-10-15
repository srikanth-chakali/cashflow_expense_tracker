import sqlite3
conn = sqlite3.connect('cashflow.db')
c = conn.cursor()
c.execute("SELECT name FROM sqlite_master WHERE type='table'")
print('Tables:', c.fetchall())
c.execute('SELECT COUNT(*) FROM expenses')
print('Expenses count:', c.fetchone()[0])
c.execute('SELECT * FROM expenses LIMIT 3')
print('Sample expenses:', c.fetchall())
c.execute('SELECT COUNT(*) FROM income')
print('Income count:', c.fetchone()[0])
c.execute('SELECT COUNT(*) FROM users')
print('Users count:', c.fetchone()[0])
c.execute("SELECT name, sql FROM sqlite_master WHERE type='table'")
for row in c.fetchall():
    print('\nTable:', row[0])
    print('SQL:', row[1])
conn.close()

