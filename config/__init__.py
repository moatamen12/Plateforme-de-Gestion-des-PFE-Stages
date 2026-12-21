# Pilote MySQL : mysqlclient (requirements.txt) est utilisé en priorité.
# Repli sur PyMySQL si mysqlclient ne s'installe pas sur une machine
# (pip install pymysql).
try:
    import MySQLdb  # noqa: F401
except ImportError:
    import pymysql

    pymysql.install_as_MySQLdb()
