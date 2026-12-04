package com.example.studentcourse.repository;

import com.example.studentcourse.entity.Enrollment;
import jakarta.persistence.EntityManager;
import jakarta.persistence.PersistenceContext;
import org.springframework.stereotype.Repository;

@Repository
public class EnrollmentRepository {

    @PersistenceContext
    private EntityManager entityManager;

    public Enrollment save(Enrollment enrollment) {
        return entityManager.merge(enrollment);
    }

    public Enrollment findById(Long id) {
        return entityManager.find(Enrollment.class, id);
    }

    public void delete(Enrollment enrollment) {
        entityManager.remove(enrollment);
    }
}
