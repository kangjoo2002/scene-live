FROM eclipse-temurin:21-jre-jammy
WORKDIR /app
COPY build/libs/scene-live.jar app.jar
USER 10001
ENTRYPOINT ["java","-jar","app.jar"]
