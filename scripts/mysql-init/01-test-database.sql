-- Local development support: the test suite uses a separate schema.
CREATE DATABASE IF NOT EXISTS humisense_test
  CHARACTER SET utf8mb4
  COLLATE utf8mb4_0900_ai_ci;

GRANT ALL PRIVILEGES ON humisense_test.* TO 'humisense'@'%';
FLUSH PRIVILEGES;
