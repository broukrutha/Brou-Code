---
name: java-maven-junit
description: Java + Maven + JUnit 5 conventions: layout, assertions, running one test class or method.
---
# Java with Maven and JUnit 5

- Code lives in src/main/java/<package>/, tests in src/test/java/<package>/<Class>Test.java.
- Run one class: run_tests target `src/test/java/com/acme/FooTest.java`; one method: `...FooTest.java::methodName` (BrouCode maps it to -Dtest=com.acme.FooTest#methodName).
- Use org.junit.jupiter.api.Test, Assertions.assertEquals(expected, actual), assertThrows(IllegalArgumentException.class, () -> ...), and @ParameterizedTest with @CsvSource for tables.
- Use BigDecimal with RoundingMode.HALF_UP for money, never double.
- Use Objects.equals and null checks where null is a valid value; Optional for "may be absent" return values.
- Keep the change compiling: update imports and every caller of a changed signature (search the whole repo).
