"""Errores de dominio. La API los traduce a códigos HTTP (404, 409, 422)."""


class ServiceError(Exception):
    status = 400


class NotFoundError(ServiceError):
    status = 404


class ConflictError(ServiceError):
    status = 409


class InvalidInputError(ServiceError):
    status = 422
