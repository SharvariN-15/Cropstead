
from db import get_db_connection

def main():
    connection = get_db_connection()

    if not connection:
        print("Database connection failed!")
        return

    try:
        print("CROPSTEAD DATABASE CONNECTED!")

        cursor = connection.cursor()
        cursor.execute("SELECT DATABASE()")
        print("Connected database:", cursor.fetchone()[0])

        cursor.execute("SHOW TABLES")
        tables = cursor.fetchall()

        print("\nAvailable Database Tables:")
        for table in tables:
            print(table[0])

        print("\nTotal Tables:", len(tables))

        cursor.close()

    finally:
        connection.close()


if __name__ == "__main__":
    main()
