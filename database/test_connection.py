
from db import get_db_connection

connection = get_db_connection()

if connection:
    print("================================")
    print(" CROPSTEAD DATABASE CONNECTED!")
    print("================================")

    cursor = connection.cursor()
    cursor.execute("SHOW TABLES")
    tables = cursor.fetchall()

    print("\nAvailable Database Tables:\n")

    for table in tables:
        print(table[0])

    print("\nTotal Tables:", len(tables))

    cursor.close()
    connection.close()

else:
    print("Database connection failed!")
