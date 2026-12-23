# Pilote MySQL : mysqlclient (requirements.txt) is used en priorité.
# Repli on PyMySQL if mysqlclient not s'installe not on a machine
# (pip install pymysql).
try:
    import MySQLdb  # noqa: F401
except ImportError:
    import pymysql

    pymysql.install_as_MySQLdb()
